---
spec_id: 260-client-facing-docs-site-structure
shape: platform
spec_hash: 2880a9642978
summary: "The docs site in eight sidebar groups, checked by check-docs.py (one group per page, recorded URLs kept or redirected, run figures generated, identity mentions, page length); a 600-word landing page with three calls to action; Proof, Is it for you?, Security and trust, The delivery flow; reference pages with one heading per system.yaml key and cplat command and no spec numbers; unattended-delivery and ADOPTING split; duplicates reduced to one page each."
tasks:
  - id: t1
    title: "Sidebar in the eight groups, redirects module, recorded URLs, and the nav and identity rules"
    files: [site/astro.config.mjs, site/redirects.mjs, site/scripts/check-dist.mjs, site/tests/urls-before.txt, scripts/docnav.py, scripts/docidentity.py, scripts/docs-identity-baseline.json, scripts/check-docs.py, tests/cplat/test_docnav_unit.py]
    covers: [AC-260.1, AC-260.2, AC-260.3, AC-260.10, AC-260.14, AC-260.15]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t0
    title: "Site package script: sync also generates the measured data"
    files: [site/package.json]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "Measured data from docs/PERFORMANCE.md: parser, generator, Measure and JourneyTable components, cost table"
    files: [site/scripts/measured.mjs, site/scripts/generate-measured.mjs, site/tests/measured.test.mjs, site/.gitignore, site/src/components/Measure.astro, site/src/components/JourneyTable.astro, docs/PERFORMANCE.md]
    covers: [AC-260.5, AC-260.6]
    parallel_safe: true
    depends_on: [t0]
    done: true
  - id: t3
    title: "Reference generator: one heading per system.yaml key and per cplat command, spec numbers stripped, checked in CI"
    files: [site/scripts/generate-reference.mjs, site/scripts/lib.mjs, site/tests/lib.test.mjs, .github/workflows/ci.yml]
    covers: [AC-260.10]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "Is it for you? and Security and trust; the value page loses its limits section"
    files: [site/src/content/docs/fit.md, site/src/content/docs/trust.md, site/src/content/docs/value.md, site/src/content/docs/compare.md, site/src/content/docs/scenarios/harden-for-audit.md, site/src/content/docs/vision/index.md, site/astro.config.mjs]
    covers: [AC-260.1, AC-260.7, AC-260.8, AC-260.15]
    parallel_safe: false
    depends_on: [t1]
    done: true
  - id: t6
    title: "The delivery flow concept page with its diagram; the merging guide links to it; autonomy levels folded into Compared with others"
    files: [site/src/content/docs/concepts/delivery-flow.md, docs/img/diagrams/delivery-flow.svg, docs/auto-merge.md, docs/autonomy-levels.md, docs/autonomy.md, site/src/content/docs/compare.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/redirects.mjs, README.md]
    covers: [AC-260.1, AC-260.3, AC-260.9, AC-260.13, AC-260.15]
    parallel_safe: false
    depends_on: [t1, t5]
    done: true
  - id: t7
    title: "Split ADOPTING.md into adopting an existing repo, migrating from 4.x and troubleshooting"
    files: [docs/ADOPTING.md, docs/migrating-from-4x.md, docs/troubleshooting.md, docs/DOMAIN-MODEL.md, docs/unattended-delivery.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/src/content/docs/scenarios/adopt-existing.md, README.md, SUPPORT.md, tests/cplat/test_161_docs.py, tests/cplat/test_plugins_114.py, tests/cplat/test_spec_agents.py]
    covers: [AC-260.12, AC-260.15]
    parallel_safe: false
    depends_on: [t1, t6]
    done: true
  - id: t8
    title: "Split unattended-delivery.md: setup guide, Run records and budgets, How a run lands, Live usage in Grafana"
    files: [docs/unattended-delivery.md, docs/run-records.md, docs/run-gates.md, docs/live-usage.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, docs/HOW-IT-WORKS.md, docs/agent-deck.md, docs/dispatch.md, docs/AGENTS.md, plugins/shared/README.md, plugins/svc/README.md, tests/cplat/test_deploy_gate_table.py, tests/cplat/test_build_replan_docs.py, tests/cplat/test_promote_digest.py]
    covers: [AC-260.1, AC-260.11, AC-260.12, AC-260.15]
    parallel_safe: false
    depends_on: [t1, t7]
    done: true
  - id: t4
    title: "Landing page of at most 600 words with three calls to action, Proof: measured runs, and the figures rule"
    files: [site/src/content/docs/index.mdx, site/src/content/docs/proof.mdx, site/src/content/docs/value.md, site/astro.config.mjs, scripts/docfigures.py, scripts/check-docs.py, tests/cplat/test_docfigures_unit.py, tests/cplat/test_225_doc_look.py]
    covers: [AC-260.1, AC-260.4, AC-260.5, AC-260.6, AC-260.15]
    parallel_safe: false
    depends_on: [t1, t2, t5, t8]
    done: true
  - id: t9
    title: "One canonical page each: the walkthrough, the domain model in Reference, the shapes table"
    files: [docs/USER-JOURNEY.md, site/src/content/docs/scenarios/ship-a-product.md, site/src/content/docs/scenarios/index.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/concepts/shapes.md, site/src/content/docs/index.mdx, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/redirects.mjs]
    covers: [AC-260.3, AC-260.11, AC-260.13, AC-260.15]
    parallel_safe: false
    depends_on: [t1, t5, t4]
    done: true
  - id: t10
    title: "Page-length rule (2,500 words, landing 600), remaining long pages brought under it, changelog fragment"
    files: [scripts/docprose.py, docs/STYLE-GUIDE.md, tests/cplat/test_docprose_length_unit.py, docs/CLUSTERS.md, docs/several-clusters.md, docs/dispatch.md, docs/dispatch-policy.md, docs/console.md, docs/DOMAIN-MODEL.md, docs/USER-JOURNEY.md, docs/auto-merge.md, docs/HOW-IT-WORKS.md, docs/QUICKSTART.md, site/src/content/docs/compare.md, site/src/content/docs/value.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, docs/changelog.d/260-client-facing-docs-site-structure.changed.md]
    covers: [AC-260.12, AC-260.15]
    parallel_safe: true
    depends_on: [t4, t6, t7, t8, t9]
    done: true
---

# Plan — 260 Client-facing docs site structure

The contract (sidebar, rule messages, data file, slugs, redirects) is in [design.md](design.md). Never edit `site/src/content/docs/get-started/watch-a-run.mdx` (AC-260.14). Every new or changed reader page must pass `check-docs.py`: lead, sentences, mean, paragraphs, replaced terms, first-use glossary links, sample markers, and commands in prose written as code (AC-260.15). No task adds an npm package.

## t0 — Site package script: sync also generates the measured data

**Files:** site/package.json
**Covers:** none
**Goal:** `npm run sync` also runs `generate-measured.mjs` (written in t2). No package is added.

**Done when:** `site/package.json` parses and its `sync` script runs `generate-measured.mjs` after the existing steps.

## t1 — Sidebar in the eight groups, redirects module, recorded URLs, and the nav and identity rules

**Files:** site/astro.config.mjs, site/redirects.mjs, site/scripts/check-dist.mjs, site/tests/urls-before.txt, scripts/docnav.py, scripts/docidentity.py, scripts/docs-identity-baseline.json, scripts/check-docs.py, tests/cplat/test_docnav_unit.py
**Covers:** AC-260.1, AC-260.2, AC-260.3, AC-260.10, AC-260.14, AC-260.15
**Goal:** The site's structure becomes checkable before any page moves. The sidebar takes the eight top-level groups with the pages that exist today. The URL list and the identity baseline are recorded from the unchanged site.

**Implementation notes:**
- First, before editing anything, build the site (`cd site && npm ci --ignore-scripts && npm run build`). Write every `dist/**/index.html` as a path with base and trailing slash into `site/tests/urls-before.txt`, sorted.
- Regroup the sidebar into Overview, Why sdlc-foundry, Get started, Concepts, Scenarios, Guides (Build, Run, Automate, Adopt, Tools), Reference, For maintainers, as in the design. Use only pages that exist now: Why holds problem, value (label "What you get"), compare and vision (label "Vision and roadmap"). Keep the one-line Get started entry and the multi-line Reference group, because tests parse them.
- `site/redirects.mjs` exports an empty `redirects` object. `astro.config.mjs` maps it into Astro's `redirects`. Confirm with a build that a sample entry produces `dist/<old>/index.html` that points at the base-prefixed target, then remove the sample.
- `check-dist.mjs`: read `site/tests/urls-before.txt` and report each missing `dist/<path>/index.html` as `<path>: recorded URL returns not found`.
- `scripts/docnav.py`: implement `check_nav(root)` to the contract (page set, sidebar parsing, exceptions, messages). In `check-docs.py`, run it when no paths are given, as rule `nav`.
- `scripts/docidentity.py`: implement `count(text, root)` and `check(root, readers)` on top of `docmedia`'s home-path, owner-name and GitHub-owner helpers. Write `scripts/docs-identity-baseline.json` from today's reader pages. Run it in `check-docs.py` as rule `identity`.
- `check-docs.py`:
  - Add to `PLAIN`: `site/src/content/docs/reference`, `site/src/content/docs/proof.mdx`, `site/src/content/docs/fit.md` and `site/src/content/docs/trust.md`.
  - Add `--generated`: check the existing `site/src/content/docs/reference/<name>.md` files named by `write('<name>.md'` in `generate-reference.mjs` with the plain-language rule only.
  - Document the new rules in the docstring.
- Unit tests in `tests/cplat/test_docnav_unit.py` cover the slug derivation, the `autogenerate` membership, the redirect exception and the identity counting.

**Done when:** `check-docs.py`, `npm run build` and `npm run check-dist` pass on the regrouped site. The acceptance tests for AC-260.2, AC-260.3 (the recorded-URL check), AC-260.10 (the reference page is in plain-language scope) and AC-260.15 (identity) pass.

## t2 — Measured data from docs/PERFORMANCE.md: parser, generator, Measure and JourneyTable components, cost table

**Files:** site/scripts/measured.mjs, site/scripts/generate-measured.mjs, site/tests/measured.test.mjs, site/package.json, site/.gitignore, site/src/components/Measure.astro, site/src/components/JourneyTable.astro, docs/PERFORMANCE.md
**Covers:** AC-260.5, AC-260.6
**Goal:** Every run figure the landing page and Proof show comes from the performance record and the test collection, generated at build time.

**Implementation notes:**
- `docs/PERFORMANCE.md`:
  - Add the table `**Cost** at API list prices` (`| # | Cost (USD) |`) under `## Tokens`, one row for each journey whose cost the record already states in prose. Change no recorded number.
  - In "Recording a journey", step 4: add a row to the cost table, and drop the instruction to update the homepage numbers.
- `site/scripts/measured.mjs` exports pure functions. `parseTables(markdown)` returns the rows of each `| # |` table, keyed by section. `journeys(tables)`, `latest(...)`, `firstUnattended(...)` and `change(...)` follow the design's field rules: first number of a cell, `≈` dropped, rows that start with text skipped, `null` for a missing value.
- `site/scripts/generate-measured.mjs` writes `site/src/data/measured.json` (contract in design). It gets the test count from `uv run --with-requirements requirements-test.txt pytest --collect-only -q tests`. It fails when `CI` is set and the count cannot be read, and otherwise falls back to the static count with a warning.
- `site/.gitignore`: add `src/data/`.
- `Measure.astro` (`k` prop, the formats in the design, an unknown key throws). `JourneyTable.astro`: newest first, no demo repository column.
- Unit tests in `site/tests/measured.test.mjs` cover table parsing on a fixture excerpt of the record, a "not comparable" row, a missing cost, and the latest and first-unattended selection.

**Done when:** `npm test` passes, `npm run sync` writes `measured.json` with journey 51 as the latest, and the acceptance tests for the data half of AC-260.5 and AC-260.6 pass.

## t3 — Reference generator: one heading per system.yaml key and per cplat command, spec numbers stripped, checked in CI

**Files:** site/scripts/generate-reference.mjs, site/scripts/lib.mjs, site/tests/lib.test.mjs, .github/workflows/ci.yml
**Covers:** AC-260.10
**Goal:** The `system.yaml` and `cplat` reference pages can be linked and searched per key and per command, and carry no spec numbers.

**Implementation notes:**
- `lib.mjs`: `plainText(s)` removes `spec NNN`, `specs NNN and MMM` and `AC-NNN.N` tokens, with their separators and any parentheses left empty. Afterwards nothing matches `\bspecs? \d{2,3}\b|\bAC-\d+\.\d+`.
- Configuration page:
  - Read the key lists named in the design from `render.py` with a regex.
  - Compute the path of each docstring example line from its indentation, map keys as `<env>`, `<component>`, `<resource>` and `<api>`, and attach a commented block such as `# scale (…)` or `# environments.<env>.autonomy` to the path it names.
  - Write one `##` per top-level key and one `###` per nested key path. Under each heading go the matching example lines as a code block and their comments as prose.
- cplat page: one `## `cplat <sub>`` per subcommand. Each holds its usage line from the docstring (passed through `plainText`) and its `--help` output. Pass the commands page and the shapes page through `plainText` too.
- `.github/workflows/ci.yml`, site job: after `npm run build`, run `uv run --with-requirements requirements-test.txt python scripts/check-docs.py --generated`.
- Unit tests in `site/tests/lib.test.mjs` cover `plainText` on the real patterns of render.py (`(spec 121: the major …)`, `spec 119: an events API`, `(none since spec 119)`) and the key-path derivation on a docstring excerpt.

**Done when:** a local build writes `reference/configuration.md` with a heading for every key of the lists, `reference/cplat.md` with a heading per subcommand, and no spec number. `check-docs.py --generated` passes, and so do the acceptance tests for AC-260.10.

## t5 — Is it for you? and Security and trust; the value page loses its limits section

**Files:** site/src/content/docs/fit.md, site/src/content/docs/trust.md, site/src/content/docs/value.md, site/src/content/docs/compare.md, site/src/content/docs/scenarios/harden-for-audit.md, site/src/content/docs/vision/index.md, site/astro.config.mjs
**Covers:** AC-260.1, AC-260.7, AC-260.8, AC-260.15
**Goal:** A prospective client gets fit, limits and maturity on one page, and what is guarded and what never happens on another.

**Implementation notes:**
- `fit.md`: the sections and anchors in the design. Move `## Honest limits` from `value.md`. `## Maturity` states single maintainer, non-commercial and best-effort support, with no hand-typed run figure.
- `trust.md`: approvals, the three things the platform never does (with the precise wording on the optional OpenTelemetry export), and the seven guard rails. Each gets a link to its concept, guide or ADR page (`/sdlc-foundry/reference/adr/NNN/`). It links to `fit/#maturity` and `community/security`.
- `value.md`: remove `## Honest limits` and link to `/sdlc-foundry/fit/#honest-limits`. Update the `value/#honest-limits` links in `compare.md`, `harden-for-audit.md` and `vision/index.md`.
- Sidebar: add Is it for you? and Security and trust to Why sdlc-foundry, in the design's order.

**Done when:** the build and `check-docs.py` pass, and so do the acceptance tests for AC-260.7 and AC-260.8.

## t6 — The delivery flow concept page with its diagram; the merging guide links to it; autonomy levels folded into Compared with others

**Files:** site/src/content/docs/concepts/delivery-flow.md, docs/img/diagrams/delivery-flow.svg, docs/auto-merge.md, docs/autonomy-levels.md, docs/autonomy.md, site/src/content/docs/compare.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/redirects.mjs, README.md
**Covers:** AC-260.1, AC-260.3, AC-260.9, AC-260.13, AC-260.15
**Goal:** The flow from spec to production is shown once, with the decisions that stay with a person. The autonomy comparison has one home.

**Implementation notes:**
- `docs/img/diagrams/delivery-flow.svg`: spec, plan, red tests, code, review, PR, merge on green, dev, staging, prod, with the person's decisions marked. Follow the AC-225.10 rules: one `<style>`, `dg-` classes, theme variables only, `viewBox`, no width or height.
- `concepts/delivery-flow.md` (`sidebar.order: 1`): one diagram with alt text of at least four words, `## Decisions that stay with you`, and links to the merging guide and How it works.
- `docs/auto-merge.md`: replace `## In short` with one sentence and a link to `/sdlc-foundry/concepts/delivery-flow/`. Keep every setup section.
- Fold `docs/autonomy-levels.md`:
  - The scale, the rating, the BMad Method and the controls go into an `## Autonomy compared` section of `compare.md`, using `/sdlc-foundry/img/autonomy-levels.svg`.
  - Its "by phase" decisions go to the delivery flow page.
  - Delete the file, and remove it from `sync-docs.mjs` and the sidebar.
  - Add the redirect `guides/autonomy-levels` → `compare`.
  - Fix the links in `README.md` and `docs/autonomy.md`.

**Done when:** the build (link validator included), `check-dist` with the recorded URLs, `check-docs.py` and `scripts/check-links.py` pass, and so do the acceptance tests for AC-260.9 and the autonomy part of AC-260.13.

## t7 — Split ADOPTING.md into adopting an existing repo, migrating from 4.x and troubleshooting

**Files:** docs/ADOPTING.md, docs/migrating-from-4x.md, docs/troubleshooting.md, docs/DOMAIN-MODEL.md, docs/unattended-delivery.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/src/content/docs/scenarios/adopt-existing.md, README.md, SUPPORT.md, tests/cplat/test_161_docs.py, tests/cplat/test_plugins_114.py, tests/cplat/test_spec_agents.py
**Covers:** AC-260.12, AC-260.15
**Goal:** Each of the three topics in ADOPTING.md gets its own page, short enough to read in one go.

**Implementation notes:**
- `docs/ADOPTING.md` keeps: Existing repo (migration), the per-shape migrations, What you get after adoption, and the section `update.py` names ("Adopt the template for skeleton updates"). Replace "New repo" and "New system" with links to the Quickstart and the user journey.
- `docs/migrating-from-4x.md` takes "Migrating from 4.x to 5.0", keeping its `### What moved where` heading and the 4.x mapping table. `docs/troubleshooting.md` takes Troubleshooting and Unattended runs. Each new page gets a lead paragraph.
- `sync-docs.mjs`: add `guides/migrate-from-4x` and `guides/troubleshooting`, and relabel `guides/adopting` "Adopting an existing repo". Sidebar: the Adopt subgroup.
- Fix the links:
  - `DOMAIN-MODEL.md` `#migrating-from-4x-to-50` and `#what-moved-where` → `migrating-from-4x.md`.
  - `unattended-delivery.md` `ADOPTING.md#unattended-runs` → `troubleshooting.md`.
  - `adopt-existing.md` `#troubleshooting` → `/sdlc-foundry/guides/troubleshooting/`.
  - The rows in README.md and SUPPORT.md.
- Update the existing tests that read these sections from ADOPTING.md (`test_161_docs.py` AC-161.8, `test_plugins_114.py` `HISTORY_SECTIONS` and the ADOPTING read, `test_spec_agents.py`) to the new files. Their assertions stay the same.

**Done when:** `check-docs.py`, `check-links.py`, the build and the updated tests pass. No part of ADOPTING has more than 2,500 words of prose: measure it with `docprose` word counting.

## t8 — Split unattended-delivery.md: setup guide, Run records and budgets, How a run lands, Live usage in Grafana

**Files:** docs/unattended-delivery.md, docs/run-records.md, docs/run-gates.md, docs/live-usage.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, docs/HOW-IT-WORKS.md, docs/agent-deck.md, docs/dispatch.md, docs/AGENTS.md, plugins/shared/README.md, plugins/svc/README.md, tests/cplat/test_deploy_gate_table.py, tests/cplat/test_build_replan_docs.py, tests/cplat/test_promote_digest.py
**Covers:** AC-260.1, AC-260.11, AC-260.12, AC-260.15
**Goal:** `unattended-delivery.md` becomes a setup guide. Run records, budgets, the landing gates and the Grafana view each get their own page.

**Implementation notes:**
- `docs/unattended-delivery.md` keeps:
  - The flow, shortened, with a link to The delivery flow.
  - Run it without a terminal session.
  - What has to be in place.
  - One GitHub App instead of personal tokens (the anchor stays: CLUSTERS.md and dispatch.md link it).
  - Feedback loops and The dispatcher, each as a short link.
  - Safety on the free plan.
- `docs/run-records.md` (slug `reference/run-records`, label "Run records and budgets") takes Run records (agent metrics, weekly retro), Auto-filed platform issues, Budgets and repeated failures, Failure summaries, A waiting session stops, and Several runs and the usage limit.
- `docs/run-gates.md` (`guides/run-gates`, "How a run lands") takes Smoke in dev, Deploy gate (its table unchanged), Unit sessions and the run allowlist, Change-aware validation in fix rounds, What a land settles by itself, and What a run no longer asks.
- `docs/live-usage.md` (`guides/live-usage`, "Live usage in Grafana") takes Live usage in Grafana and Watching runs live.
- Keep the section anchors as they are, so a link only changes its file. Fix the links in `HOW-IT-WORKS.md`, `agent-deck.md`, `dispatch.md`, `AGENTS.md` and the two plugin READMEs. A README-only change needs no plugin version bump.
- `sync-docs.mjs` and the sidebar: the three new pages in Reference, Automate and Tools.
- Point the existing tests that read these sections at the new files (`test_deploy_gate_table.py` → `docs/run-gates.md`, `test_build_replan_docs.py`, and the doc parameter of `test_promote_digest.py`). Their assertions stay the same.

**Done when:** each of the four pages has at most 2,500 words of prose. The build, `check-docs.py`, `check-links.py`, the updated tests, and the acceptance tests for AC-260.11 (run records) and the unattended part of AC-260.12 pass.

## t4 — Landing page of at most 600 words with three calls to action, Proof: measured runs, and the figures rule

**Files:** site/src/content/docs/index.mdx, site/src/content/docs/proof.mdx, site/src/content/docs/value.md, site/astro.config.mjs, scripts/docfigures.py, scripts/check-docs.py, tests/cplat/test_docfigures_unit.py, tests/cplat/test_225_doc_look.py
**Covers:** AC-260.1, AC-260.4, AC-260.5, AC-260.6, AC-260.15
**Goal:** A visitor learns in 30 seconds what they get, what they need and where to go. Every run figure on the landing page and on Proof is generated.

**Implementation notes:**
- Rewrite `index.mdx` to the design:
  - The hero tagline names both halves.
  - Exactly three hero actions (Quickstart, See a full run → `/sdlc-foundry/proof/`, Is it for you? → `/sdlc-foundry/fit/`).
  - At most three differentiators, then the link to `compare`.
  - One `**You need**` paragraph.
  - Measured figures only through `<Measure/>`, the test count as `tests.atLeast`.
  - No other CTA or `LinkCard`.
  - At most 600 words.
- `proof.mdx`: `<JourneyTable/>`, the latest journey from `<Measure/>`, `## Method` in at most five sentences, and a link to the performance record. No demo repository, organisation or account. Sidebar: add Proof: measured runs to Why, in the design's order.
- `value.md`: replace the Evidence table and the "Agent cost" figure with a link to Proof.
- `scripts/docfigures.py`: `check_figures(page, rel)` to the contract, run by `check-docs.py` as rule `figures` on the two pages.
- `tests/cplat/test_225_doc_look.py`: update the landing test to the three actions of AC-260.4, which supersedes AC-225.9's one action and four cards. AC-161.9 still holds: Quickstart is the first action.
- Unit tests in `tests/cplat/test_docfigures_unit.py` cover `84 min`, `USD 12.93`, `−75 %` and `11,000 tests` failing, and `<Measure k="latest.minutes"/>`, versions and dates passing.

**Done when:** the build, `check-dist`, `check-docs.py` and the updated landing test pass, and so do the acceptance tests for AC-260.4, AC-260.5 and AC-260.6.

## t9 — One canonical page each: the walkthrough, the domain model in Reference, the shapes table

**Files:** docs/USER-JOURNEY.md, site/src/content/docs/scenarios/ship-a-product.md, site/src/content/docs/scenarios/index.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/concepts/shapes.md, site/src/content/docs/index.mdx, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/redirects.mjs
**Covers:** AC-260.3, AC-260.11, AC-260.13, AC-260.15
**Goal:** The topics the audit found twice each get one canonical page. The other copy becomes a link or a redirect.

**Implementation notes:**
- Walkthrough:
  - Merge what only `scenarios/ship-a-product.md` has (What you get, Check it) into `docs/USER-JOURNEY.md`, then delete the scenario file.
  - In the Scenarios group and in `scenarios/index.md`, "Ship a system from zero" points at `/sdlc-foundry/guides/user-journey/`.
  - Add the redirect `scenarios/ship-a-system` → `guides/user-journey`.
  - Keep every sentence existing tests read in USER-JOURNEY.md: the starter install and `devbox run cluster-up` before Chapter 1, the cache, broker, scale and upgrade chapters, `/system:release`, and the BACKUP-AND-RESTORE.md link.
- In USER-JOURNEY.md, replace "The mental model" with a short link to the domain model concept. Replace "Honest limits to mention when presenting" with a link to `/sdlc-foundry/fit/#honest-limits`.
- Domain model:
  - `sync-docs.mjs` publishes `docs/DOMAIN-MODEL.md` at `reference/domain-model`.
  - The sidebar lists it in Reference as "Domain model in depth".
  - Add the redirect `guides/domain-model` → `reference/domain-model`.
  - `concepts/domain-model.md` links there instead of the guide.
  - The file name and `#one-file-per-system` stay.
- `concepts/shapes.md`: remove the `<!-- generated: shapes -->` table region, keep the inline list region, and link to `/sdlc-foundry/reference/shapes/`.
- `index.mdx`: update the links to `scenarios/ship-a-system/` and `guides/domain-model/`, if they are still there.

**Done when:** the build, `check-dist` with the recorded URLs, `check-docs.py` (nav included) and the existing USER-JOURNEY, DOMAIN-MODEL and shapes tests pass. The acceptance tests for AC-260.11 and AC-260.13 pass too.

## t10 — Page-length rule (2,500 words, landing 600), remaining long pages brought under it, changelog fragment

**Files:** scripts/docprose.py, docs/STYLE-GUIDE.md, tests/cplat/test_docprose_length_unit.py, docs/CLUSTERS.md, docs/several-clusters.md, docs/dispatch.md, docs/dispatch-policy.md, docs/console.md, docs/DOMAIN-MODEL.md, docs/USER-JOURNEY.md, docs/auto-merge.md, docs/HOW-IT-WORKS.md, docs/QUICKSTART.md, site/src/content/docs/compare.md, site/src/content/docs/value.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, docs/changelog.d/260-client-facing-docs-site-structure.changed.md
**Covers:** AC-260.12, AC-260.15
**Goal:** No reader page holds more than 2,500 words of prose, and the landing page no more than 600. CI keeps it that way.

**Implementation notes:**
- `docprose.check_prose`: add the page-length problem to the contract (2,500 words, or 600 for `site/src/content/docs/index.mdx`, counted as in the design's Landing section). Write both limits into `docs/STYLE-GUIDE.md` next to the other readability limits.
- Run `check-docs.py`. For each page over the limit, trim first: replace passages that repeat a Reference page, the delivery flow or the run records with a link.
- Split only where trimming is not enough:
  - `docs/CLUSTERS.md`: "Several clusters" and "Splitting a repo with several systems" go to `docs/several-clusters.md` (`guides/several-clusters`, Guides › Run).
  - `docs/dispatch.md`: the policy file, budget, plan usage sensor, verbs and state go to `docs/dispatch-policy.md` (`reference/dispatcher`, Reference).
  - Add each split to `sync-docs.mjs` and the sidebar. Leave a listed file you do not need uncreated.
- Keep every sentence and section an existing test reads (for DOMAIN-MODEL.md: Scaling an instance, Upgrading a resource, the resource, cache, broker, bucket, backup and schedule texts, `#one-file-per-system`). If a page cannot get under the limit without breaking one, stop and report the page and the test.
- Unit tests in `tests/cplat/test_docprose_length_unit.py` cover a page of 2,501 words failing with its count, a page whose code, tables and comments push it over passing, and the landing limit of 600.
- Write the changelog fragment `docs/changelog.d/260-client-facing-docs-site-structure.changed.md`.

**Done when:** `check-docs.py`, `check-links.py`, the build, `check-dist` and `cplat platform pr-check` pass. The acceptance tests for AC-260.12 and AC-260.15 pass.
