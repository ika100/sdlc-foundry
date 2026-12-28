---
spec_id: 225-reader-docs-whose-samples-run-and-that
shape: platform
spec_hash: 57166baa0ac2
summary: "Every shell, console and YAML block on a reader page carries a sample marker and runs where it can (fast suite, cluster e2e); check-docs.py also checks cplat commands and flags, shapes, agents, generated lists, readability, replaced terms, glossary links and images; the site gets Starlight steps, asides and tabs, theme-coloured inline diagrams, a contrast and no-third-party build test, and recordings from real runs with neutral names. Three PRs: samples and consistency, text, look."
tasks:
  # ---------------- PR 1: samples and consistency with the code ----------------
  - id: t1
    title: "[pr1] Sample markers: docsamples.py (pages, blocks, markers, list CLI), the samples rule and ADVISORY/--strict in check-docs.py"
    files: [scripts/docsamples.py, scripts/check-docs.py]
    covers: [AC-225.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "[pr1] Site: a manual block shows 'Not run automatically: <reason>' (remark plugin)"
    files: [site/src/plugins/remark-sample-notes.mjs, site/astro.config.mjs, site/src/styles/custom.css]
    covers: [AC-225.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: "[pr1] Sample runner docsamples_run.py: fast and e2e execution, normalisation, output comparison"
    files: [scripts/docsamples_run.py]
    covers: [AC-225.2, AC-225.3]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: "[pr1] check-docs code references: cplat subcommands and flags, shapes, plugin:agent, generated shape and starter lists"
    files: [scripts/docrefs.py, scripts/check-docs.py]
    covers: [AC-225.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "[pr1] Cluster e2e runs the e2e doc blocks in page order and prints their count"
    files: [tests/e2e/run.sh]
    covers: [AC-225.3]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: c1
    title: "[pr1] Mark, run and fix blocks; check statements: quickstart, local cluster, watch a run"
    files: [docs/QUICKSTART.md, site/src/content/docs/get-started/local-cluster.md, site/src/content/docs/get-started/watch-a-run.mdx, docs/specs/225-reader-docs-whose-samples-run-and-that/record/pages-get-started.md]
    covers: [AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: c2
    title: "[pr1] Mark, run and fix blocks; check statements: concepts pages"
    files: [site/src/content/docs/concepts/addons.md, site/src/content/docs/concepts/agents.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/concepts/environments.md, site/src/content/docs/concepts/gitops-model.md, site/src/content/docs/concepts/guard-rails.md, site/src/content/docs/concepts/index.md, site/src/content/docs/concepts/secrets.md, site/src/content/docs/concepts/shapes.md, docs/specs/225-reader-docs-whose-samples-run-and-that/record/pages-concepts.md]
    covers: [AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: c3
    title: "[pr1] Mark, run and fix blocks; check statements: scenarios pages"
    files: [site/src/content/docs/scenarios/addons-secrets-observability.md, site/src/content/docs/scenarios/adopt-existing.md, site/src/content/docs/scenarios/backup-and-restore.md, site/src/content/docs/scenarios/build-a-feature.md, site/src/content/docs/scenarios/extend-the-platform.md, site/src/content/docs/scenarios/harden-for-audit.md, site/src/content/docs/scenarios/index.md, site/src/content/docs/scenarios/own-clusters.md, site/src/content/docs/scenarios/project-management-app.md, site/src/content/docs/scenarios/promote-safely.md, site/src/content/docs/scenarios/ship-a-product.md, docs/specs/225-reader-docs-whose-samples-run-and-that/record/pages-scenarios.md]
    covers: [AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: c4
    title: "[pr1] Mark, run and fix blocks; check statements: docs guides A to M"
    files: [docs/ADOPTING.md, docs/ARCHITECTURE.md, docs/BACKUP-AND-RESTORE.md, docs/CLUSTERS.md, docs/DOMAIN-MODEL.md, docs/HOW-IT-WORKS.md, docs/autonomy.md, docs/console.md, docs/dispatch.md, docs/specs/225-reader-docs-whose-samples-run-and-that/record/pages-guides-a-m.md]
    covers: [AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: c5
    title: "[pr1] Mark, run and fix blocks; check statements: docs guides N to Z"
    files: [docs/REVIEWING-A-SPEC.md, docs/UPGRADES.md, docs/USER-JOURNEY.md, docs/templates.md, docs/unattended-delivery.md, docs/specs/225-reader-docs-whose-samples-run-and-that/record/pages-guides-n-z.md]
    covers: [AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: c6
    title: "[pr1] Mark, run and fix blocks; check statements: README, landing and the other site pages"
    files: [README.md, site/src/content/docs/index.mdx, site/src/content/docs/compare.md, site/src/content/docs/problem.md, site/src/content/docs/value.md, site/src/content/docs/vision/index.md, docs/specs/225-reader-docs-whose-samples-run-and-that/record/pages-other.md]
    covers: [AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: e1
    title: "[pr1] Enforce the samples and code-refs rules; the fast suite runs every fast block; changelog fragment"
    files: [scripts/check-docs.py, tests/cplat/test_doc_samples_pages.py, docs/changelog.d/225-doc-samples-run.added.md]
    covers: [AC-225.1, AC-225.2, AC-225.6]
    parallel_safe: false
    depends_on: [c1, c2, c3, c4, c5, c6, t5]
    done: true
  - id: r1
    title: "[pr1] Real run on fresh repos and the local cluster: the verification record of every block and page"
    files: [docs/specs/225-reader-docs-whose-samples-run-and-that/record/README.md, docs/specs/225-reader-docs-whose-samples-run-and-that/record/blocks.md, README.md, docs/QUICKSTART.md, docs/ADOPTING.md, docs/ARCHITECTURE.md, docs/BACKUP-AND-RESTORE.md, docs/CLUSTERS.md, docs/DOMAIN-MODEL.md, docs/HOW-IT-WORKS.md, docs/REVIEWING-A-SPEC.md, docs/UPGRADES.md, docs/USER-JOURNEY.md, docs/autonomy.md, docs/console.md, docs/dispatch.md, docs/templates.md, docs/unattended-delivery.md, site/src/content/docs/index.mdx, site/src/content/docs/compare.md, site/src/content/docs/problem.md, site/src/content/docs/value.md, site/src/content/docs/vision/index.md, site/src/content/docs/get-started/local-cluster.md, site/src/content/docs/get-started/watch-a-run.mdx, site/src/content/docs/concepts/addons.md, site/src/content/docs/concepts/agents.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/concepts/environments.md, site/src/content/docs/concepts/gitops-model.md, site/src/content/docs/concepts/guard-rails.md, site/src/content/docs/concepts/index.md, site/src/content/docs/concepts/secrets.md, site/src/content/docs/concepts/shapes.md, site/src/content/docs/scenarios/addons-secrets-observability.md, site/src/content/docs/scenarios/adopt-existing.md, site/src/content/docs/scenarios/backup-and-restore.md, site/src/content/docs/scenarios/build-a-feature.md, site/src/content/docs/scenarios/extend-the-platform.md, site/src/content/docs/scenarios/harden-for-audit.md, site/src/content/docs/scenarios/index.md, site/src/content/docs/scenarios/own-clusters.md, site/src/content/docs/scenarios/project-management-app.md, site/src/content/docs/scenarios/promote-safely.md, site/src/content/docs/scenarios/ship-a-product.md]
    covers: [AC-225.4, AC-225.5]
    parallel_safe: false
    depends_on: [e1]
    done: true
  # ---------------- PR 2: text and readability ----------------
  - id: t6
    title: "[pr2] Readability, replaced-term and glossary first-use rules: docprose.py, wired into check-docs.py (advisory)"
    files: [scripts/docprose.py, scripts/check-docs.py]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [r1]
    done: true
  - id: t7
    title: "[pr2] Style guide and glossary page (site: Reference), synced and in the sidebar"
    files: [docs/STYLE-GUIDE.md, docs/GLOSSARY.md, site/scripts/sync-docs.mjs, site/astro.config.mjs]
    covers: [AC-225.8]
    parallel_safe: true
    depends_on: [r1]
    done: true
  - id: d1
    title: "[pr2] Rewrite to the style bar with glossary links: quickstart, local cluster, watch a run"
    files: [docs/QUICKSTART.md, site/src/content/docs/get-started/local-cluster.md, site/src/content/docs/get-started/watch-a-run.mdx]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
  - id: d2
    title: "[pr2] Rewrite to the style bar with glossary links: concepts pages"
    files: [site/src/content/docs/concepts/addons.md, site/src/content/docs/concepts/agents.md, site/src/content/docs/concepts/domain-model.md, site/src/content/docs/concepts/environments.md, site/src/content/docs/concepts/gitops-model.md, site/src/content/docs/concepts/guard-rails.md, site/src/content/docs/concepts/index.md, site/src/content/docs/concepts/secrets.md, site/src/content/docs/concepts/shapes.md]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
  - id: d3
    title: "[pr2] Rewrite to the style bar with glossary links: scenarios pages"
    files: [site/src/content/docs/scenarios/addons-secrets-observability.md, site/src/content/docs/scenarios/adopt-existing.md, site/src/content/docs/scenarios/backup-and-restore.md, site/src/content/docs/scenarios/build-a-feature.md, site/src/content/docs/scenarios/extend-the-platform.md, site/src/content/docs/scenarios/harden-for-audit.md, site/src/content/docs/scenarios/index.md, site/src/content/docs/scenarios/own-clusters.md, site/src/content/docs/scenarios/project-management-app.md, site/src/content/docs/scenarios/promote-safely.md, site/src/content/docs/scenarios/ship-a-product.md]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
  - id: d4
    title: "[pr2] Rewrite to the style bar with glossary links: docs guides A to M"
    files: [docs/ADOPTING.md, docs/ARCHITECTURE.md, docs/BACKUP-AND-RESTORE.md, docs/CLUSTERS.md, docs/DOMAIN-MODEL.md, docs/HOW-IT-WORKS.md, docs/autonomy.md, docs/console.md, docs/dispatch.md]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
  - id: d5
    title: "[pr2] Rewrite to the style bar with glossary links: docs guides N to Z"
    files: [docs/REVIEWING-A-SPEC.md, docs/UPGRADES.md, docs/USER-JOURNEY.md, docs/templates.md, docs/unattended-delivery.md]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
  - id: d6
    title: "[pr2] Rewrite to the style bar with glossary links: README, landing and the other site pages"
    files: [README.md, site/src/content/docs/index.mdx, site/src/content/docs/compare.md, site/src/content/docs/problem.md, site/src/content/docs/value.md, site/src/content/docs/vision/index.md]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
  - id: e2
    title: "[pr2] Enforce the prose and glossary rules; changelog fragment"
    files: [scripts/check-docs.py, docs/changelog.d/225-reader-pages-read-well.added.md]
    covers: [AC-225.7, AC-225.8]
    parallel_safe: false
    depends_on: [d1, d2, d3, d4, d5, d6]
    done: true
  # ---------------- PR 3: look ----------------
  - id: t8
    title: "[pr3] Build tests: no third-party request, copy buttons and titles (check-dist.mjs); theme contrast (contrast.mjs); wired into CI"
    files: [site/scripts/check-dist.mjs, site/scripts/contrast.mjs, site/package.json, .github/workflows/ci.yml, .github/workflows/pages.yml]
    covers: [AC-225.10, AC-225.11]
    parallel_safe: true
    depends_on: [e2]
    done: true
  - id: t9
    title: "[pr3] Media rule (alt text, docs/media.yml, recording scan) and scrub-recording.py; list the images that stay (advisory)"
    files: [scripts/docmedia.py, scripts/check-docs.py, scripts/scrub-recording.py, docs/media.yml]
    covers: [AC-225.12]
    parallel_safe: true
    depends_on: [e2]
    done: true
  - id: t11
    title: "[pr3] Sync transforms: GitHub alerts to asides, steps and tabs regions to MDX"
    files: [site/scripts/lib.mjs, site/scripts/sync-docs.mjs, site/.gitignore]
    covers: [AC-225.9]
    parallel_safe: true
    depends_on: [e2]
    done: true
  - id: l2
    title: "[pr3] Landing: one quickstart action in the hero, cards to Get started, Concepts, Scenarios and Guides"
    files: [site/src/content/docs/index.mdx]
    covers: [AC-225.9]
    parallel_safe: true
    depends_on: [e2]
    done: true
  - id: t10
    title: "[pr3] Theme: explicit light and dark palette meeting the contrast bar, code-block colours, inline-diagram plugin"
    files: [site/src/styles/custom.css, site/astro.config.mjs, site/src/plugins/rehype-inline-diagrams.mjs]
    covers: [AC-225.10, AC-225.11]
    parallel_safe: true
    depends_on: [t8]
    done: true
  - id: l1
    title: "[pr3] Quickstart and local-cluster page: Starlight steps, asides and macOS/Linux tabs"
    files: [docs/QUICKSTART.md, site/src/content/docs/get-started/local-cluster.md, site/src/content/docs/get-started/local-cluster.mdx, tests/cplat/test_161_docs.py, tests/cplat/test_174_plugin_deps.py]
    covers: [AC-225.9]
    parallel_safe: true
    depends_on: [t11]
    done: true
  - id: l4
    title: "[pr3] Terminal recordings from a real local run with neutral names: cast, GIF, walkthrough chapters"
    files: [site/public/demo/demo-run.cast.gz, docs/img/demo.gif, site/src/components/demo-steps.ts, site/src/components/DemoWalkthrough.astro, site/src/content/docs/get-started/watch-a-run.mdx, site/src/content/docs/index.mdx, README.md, docs/media.yml, docs/specs/225-reader-docs-whose-samples-run-and-that/record/media.md]
    covers: [AC-225.12]
    parallel_safe: true
    depends_on: [t9, l2]
    done: true
  - id: l3
    title: "[pr3] Four theme-coloured SVG diagrams: SDLC loop, GitOps and promotion, environments, domain model"
    files: [docs/img/diagrams/sdlc-loop.svg, docs/img/diagrams/gitops-promotion.svg, docs/img/diagrams/environments.svg, docs/img/diagrams/domain-model.svg, site/src/content/docs/concepts/agents.md, site/src/content/docs/concepts/gitops-model.md, site/src/content/docs/concepts/environments.md, site/src/content/docs/concepts/domain-model.md]
    covers: [AC-225.10]
    parallel_safe: true
    depends_on: [t10]
    done: true
  - id: l5
    title: "[pr3] Screenshots from the real local run with neutral names on the watch-a-run page"
    files: [site/public/demo/shots/web.png, site/public/demo/shots/api-docs.png, site/public/demo/shots/argocd.png, site/public/demo/shots/grafana.png, site/public/demo/shots/tempo.png, site/public/demo/shots/loki.png, site/public/demo/shots/k9s.png, site/src/content/docs/get-started/watch-a-run.mdx, docs/media.yml, docs/specs/225-reader-docs-whose-samples-run-and-that/record/media.md]
    covers: [AC-225.12]
    parallel_safe: true
    depends_on: [l4]
    done: true
  - id: e3
    title: "[pr3] Enforce the media rule; changelog fragment"
    files: [scripts/check-docs.py, docs/changelog.d/225-docs-site-look.changed.md]
    covers: [AC-225.9, AC-225.10, AC-225.11, AC-225.12]
    parallel_safe: false
    depends_on: [l1, l3, l5, t10]
    done: true
human_steps:
  - "Before PR 3 merges, look at every new recording and screenshot (docs/media.yml) and confirm it shows no GitHub account, organisation, home path or other personal data; only a person can judge pixels."
---

# Plan — 225 Reader docs whose samples run and that read well

The contract (marker grammar, problem lines, runner, generated regions, prose rules, glossary format, media list, build checks) is in [design.md](design.md); every task follows it exactly. The work lands as three PRs in order: `[pr1]` (samples and consistency), `[pr2]` (text) and `[pr3]` (look). Within a PR the tool tasks come first, so the page tasks can check their pages with `--strict`. The last task of each PR (`e1`, `e2`, `e3`) makes that PR's rules fail CI.

Reader pages in every task: `README.md`, the `docs/` guides that the site publishes and the hand-written site pages, as in design.md. Never edit or check `docs/AGENTS.md`, ADRs, specs, the changelog, `PERFORMANCE.md`, `BASELINES.md`, the backlog, plugin READMEs or the generated reference. Guide text names ADRs, never spec numbers. `check-docs.py` must stay fast (no subprocess per page, each source read once).

## t1 — [pr1] Sample markers and the samples rule

**Files:** scripts/docsamples.py, scripts/check-docs.py
**Covers:** AC-225.1
**Goal:** every shell, console or YAML block on a reader page without a valid marker gives one problem line with file and line. Illustrations stay honest.

**Implementation notes:**
- `docsamples.py`: `Block`, `reader_pages`, `blocks`, `sample_system` and `check_samples` as in design.md.
- `reader_pages` reads the `src: 'docs/…'` entries of `site/scripts/sync-docs.mjs` with one regex, then subtracts the exclusions. It adds `README.md` and the site pages outside `SITE_GENERATED`.
- Markers come in both forms (`<!-- -->` for `.md`, `{/* */}` for `.mdx`) and may be indented inside lists.
- YAML illustrations are checked with `yaml.safe_load`. Manifests are checked with the existing `check_manifest` of check-docs.py: move it into `docsamples` and import it back.
- `list` CLI with `--marker`, `--json` and pages.
- `check-docs.py` gets these changes:
  - problems carry a rule id internally (`samples`, later `code-refs`, `prose`, `glossary` and `media`), and `check_page` keeps returning `list[str]` of the texts;
  - `ADVISORY = {"samples"}`: an advisory problem prints as `WARN <text>` and is not counted;
  - `--strict` counts everything;
  - the summary line stays `OK: 0 problem(s) in the user-facing docs`, with ` (<k> advisory)` appended when there is any;
  - the new rules run on reader pages only, and the old rules keep their page set;
  - the module docstring names the new options.

**Done when:** the acceptance tests for AC-225.1 (checker part) pass, `tests/cplat/test_161_docs.py` still passes, and `python scripts/check-docs.py` still exits 0 on the repository.

## t2 — [pr1] Manual notes on the site

**Files:** site/src/plugins/remark-sample-notes.mjs, site/astro.config.mjs, site/src/styles/custom.css
**Covers:** AC-225.1
**Goal:** on the site a `manual` block shows `Not run automatically: <reason>` directly above it, and the other markers leave no trace.

**Implementation notes:**
- A remark plugin over `html` nodes (`.md`) and `mdxFlowExpression` comment nodes (`.mdx`) that match the marker grammar. For `manual`, replace the node with `<p class="sample-manual">Not run automatically: <reason></p>` (the reason HTML-escaped). Remove the other marker nodes.
- Register it in `markdown.remarkPlugins` of `astro.config.mjs`.
- `.sample-manual` style: a small muted note with the accent border, readable in both themes.
- Export the transform as a pure function so a `node --test` test can call it.

**Done when:** the acceptance tests for AC-225.1 (site part) pass and `npm ci && npm test && npm run build` succeeds in `site/` (lock file unchanged).

## t3 — [pr1] Sample runner

**Files:** scripts/docsamples_run.py
**Covers:** AC-225.2, AC-225.3
**Goal:** `run_block`, `run_page`, `normalise`, `matches` and the CLI of design.md, for `fast` and `e2e`.

**Implementation notes:**
- `fast`: a fresh `tempfile` scratch per block. Shims for `cplat` and `gh`, proxy variables pointing to a closed port, `UV_OFFLINE=1`, a git identity and no inherited `CPLAT_*`.
- `repo=<shape>`: generate with copier once per process into a cache (a module-level dict), then `shutil.copytree` per block.
- `file=` blocks feed every later `fast` block on the page.
- console blocks: split commands from expected output, run them in one `bash` and compare.
- `e2e`: the cwd from `cwd=`, then the name substitution of the page's sample system to `--system`, and the port.
- Failure reasons and output lines exactly as in design.md. Exit 1 when any block failed.
- No network access of its own. Timeouts 60 s (`fast`) and 600 s (`e2e`).

**Done when:** the acceptance tests for AC-225.2 and the runner part of AC-225.3 pass (synthetic pages). `python scripts/docsamples_run.py --mode fast docs/QUICKSTART.md` runs and prints its count line.

## t4 — [pr1] Code references and generated lists

**Files:** scripts/docrefs.py, scripts/check-docs.py
**Covers:** AC-225.6
**Goal:** the rule `code-refs` of design.md (cplat subcommands, flags, shapes, agents, generated regions) and `--write-generated`.

**Implementation notes:**
- `docrefs.py` imports `cplat` (for `NOUNS`, `PLUMBING` and `MOVED`) and parses its docstring usage lines.
- Flag sets: the string literals of the resolved module and its `scripts/cplat` imports up to depth 2, cached per module.
- Shapes come from `core.registry.load_all()`, or `shapes.yml` read once; agents from `plugins/*/agents/*.md`; the starter set from `check-docs.STARTER`.
- Generated regions: render, compare, rewrite. The region content is excluded from all other rules.
- `check-docs.py` calls `docrefs` on reader pages with rule id `code-refs`, which goes into `ADVISORY`. Add `--write-generated`.
- Self-check, kept as a unit test in the coder's own tests: every `cplat` usage line of `cplat.py`'s docstring passes the rule, so the flag scan is never stricter than the documented usage.

**Done when:** the acceptance tests for AC-225.6 pass and `python scripts/check-docs.py` still exits 0.

## t5 — [pr1] The cluster e2e runs the e2e doc blocks

**Files:** tests/e2e/run.sh
**Covers:** AC-225.3
**Goal:** the last step of the `core` part runs every `e2e` block of the reader pages in page order against the e2e's system. A failing block fails the e2e with page and line, and the count is printed.

**Implementation notes:**
- `step "Doc blocks of the reader pages (e2e markers)"` inside `in_part … core`, after the ship steps.
- Run `python3 "$root/scripts/docsamples_run.py" --mode e2e --work "$work" --system e2e --port "$port"`, with `LOCAL_CLUSTER=$cluster`, `WITH_ARGO=0` and `REGISTRY_PORT=$regport` exported and the devbox shim on `PATH`.
- On failure: `fail "doc block <rel>:<line>: <reason>"` from the runner's `FAIL` line.
- Keep `scripts/check-e2e-probes.py` green. Update the header comment with one line on the doc blocks.

**Done when:** `bash -n tests/e2e/run.sh` passes, `scripts/check-e2e-probes.py` passes, and the step prints `doc blocks: 0 run, 0 failed` when no page has `e2e` blocks yet (proven in r1 on the real cluster).

## c1 to c6 — [pr1] Mark, run and fix blocks; check statements (one task per page group)

**Files:** see each task's `files`. Each task writes its own `record/pages-<group>.md`.
**Covers:** AC-225.1, AC-225.2, AC-225.3, AC-225.5, AC-225.6
**Goal:** every shell, console and YAML block of the group's pages carries the right marker and works as shown. Every behaviour statement on them matches the current code.

**Implementation notes:**
- Give each block one marker:
  - `fast` when it runs without cluster and network (with `repo=<shape>` where the page means a generated repo);
  - `e2e` when it needs the local cluster;
  - `output` for shown output;
  - `illustration` for fragments and usage lines, which must keep or gain a `<placeholder>`;
  - `manual: <reason>` for GitHub, paid services or prod.
- Run `python scripts/docsamples_run.py --mode fast <pages>` and fix every failing block, or its shown output, until all pass.
- Use `<!-- sample-system: <name> -->` where the page's system is not in its first manifest.
- Run `python scripts/check-docs.py --write-generated`, and put the generated `shapes` and `starter` regions where a page lists the shapes or the starter set (for example `concepts/shapes.md`, the quickstart, `local-cluster.md`, `USER-JOURNEY.md`).
- Compare every statement about behaviour against the source and fix or complete the page: what a command does, its flags and defaults, the files it writes, the agents it calls, step order, environments, autonomy levels, template contents, versions and requirements. Sources are `plugins/*/commands/*.md`, `plugins/*/agents/*.md`, `scripts/cplat/*`, `templates/*`, `shapes.yml` and `devbox.json`.
- Write `record/pages-<group>.md` (design.md, Data): one row per page and the statements compared with their sources.
- Keep the tests of spec 161 green (the quickstart's manifest, step headings, `**You will see**` / `**If …**` and the starter install line).
- Do not rewrite prose for readability here (that is pr2), and do not change looks (pr3).

**Done when:** `python scripts/check-docs.py --strict <the task's pages>` reports no `samples` or `code-refs` problem, `python scripts/docsamples_run.py --mode fast <the task's pages>` reports 0 failed, and `tests/cplat/test_161_docs.py` passes.

## e1 — [pr1] Enforce samples and code-refs; the fast suite runs the pages

**Files:** scripts/check-docs.py, tests/cplat/test_doc_samples_pages.py, docs/changelog.d/225-doc-samples-run.added.md
**Covers:** AC-225.1, AC-225.2, AC-225.6
**Goal:** CI and `devbox run quality` fail on an unmarked block, a wrong cplat command or flag, an unknown shape or agent, and a stale generated list. The fast suite runs every `fast` block of the reader pages.

**Implementation notes:**
- Remove `samples` and `code-refs` from `ADVISORY`.
- `test_doc_samples_pages.py`: `test_fast_blocks_pass[<rel>]`, parametrised over `reader_pages()` with `fast` blocks, asserting that `run_page(mode="fast")` has no failure and printing the `FAIL` lines. It needs no network and takes at most 60 s under `-n auto`.
- Fragment: one paragraph in the existing style. It names the markers, the fast and e2e runs and the new check-docs rules, and links to `../specs/225-reader-docs-whose-samples-run-and-that/spec.md`.

**Done when:** `python scripts/check-docs.py` exits 0 with no advisory left for these rules, `devbox run test-fast` passes, and `cplat platform pr-check` passes its fragment and links rules.

## r1 — [pr1] Real run and the verification record

**Files:** record/README.md, record/blocks.md, and every reader page (only to fix what the run finds)
**Covers:** AC-225.4, AC-225.5
**Goal:** one real run of every marked block on fresh repos and the local cluster, recorded block by block, with every failure fixed.

**Implementation notes:**
- In a fresh scratch folder, neutral names (`~/work`, `demo-org`): run `docsamples_run.py --mode fast` over all reader pages.
- Run the cluster e2e (`E2E_PART=core bash tests/e2e/run.sh`, needs Docker and k3d) so the `e2e` blocks run on a local cluster. Run `devbox run cluster-up` in a fresh `--no-github` system for the quickstart and local-cluster steps that are `e2e`.
- Steps that need GitHub, a paid service or prod stay `manual`, with their reason.
- Fix each failing block on its page and rerun it. Record `fixed: <what was wrong>`.
- `record/blocks.md`: every row of `docsamples.py list` over the reader pages with marker and result, as in design.md.
- `record/README.md`: the platform version (latest released version in `docs/CHANGELOG.md` plus the commit), the date, the machine kind (macOS or Linux, cluster k3d), links to `blocks.md` and each `pages-<group>.md`, and the count per result.
- No row may be failing at the end.

**Done when:** `record/blocks.md` lists every marked block with no failing result, `python scripts/check-docs.py` and `devbox run test-fast` pass, and the e2e log shows the `doc blocks:` line with 0 failed.

## t6 — [pr2] Prose, term and glossary rules

**Files:** scripts/docprose.py, scripts/check-docs.py
**Covers:** AC-225.7, AC-225.8
**Goal:** the rules `prose` and `glossary` of design.md, with the exact problem lines, advisory until e2.

**Implementation notes:**
- `docprose.py`:
  - `prose(page_text, rel) -> list[Para(line, text, is_lead_candidate)]` and `sentences(text) -> list[str]`, with the abbreviation, decimal and version rules;
  - `check_prose(...)`, plus `check_terms` against the style guide's `## Terms` table;
  - `glossary(path) -> list[Entry(term, aliases, anchor, home)]`;
  - `check_glossary_links(...)`, using the longest-first match, the plural forms and the accepted link targets per page kind;
  - the cross-check that every style-guide term has a glossary entry.
- A missing `docs/STYLE-GUIDE.md` or `docs/GLOSSARY.md` gives the rules nothing to check and no crash, because t7 lands them in parallel.
- `check-docs.py`: run both rules on reader pages; add `docs/STYLE-GUIDE.md` to the exclusions; exempt the glossary itself from the `glossary` rule. Add `prose` and `glossary` to `ADVISORY`.
- Splash pages: the lead is `hero.tagline` from the front matter.
- Runtime: one pass per page, with compiled regexes for all terms.

**Done when:** the acceptance tests for AC-225.7 and the checker part of AC-225.8 pass, and `python scripts/check-docs.py` exits 0 (advisory warnings allowed).

## t7 — [pr2] Style guide and glossary

**Files:** docs/STYLE-GUIDE.md, docs/GLOSSARY.md, site/scripts/sync-docs.mjs, site/astro.config.mjs
**Covers:** AC-225.8
**Goal:** a style guide with the numbered rules of AC-225.7 and the term list taken from `docs/DOMAIN-MODEL.md`, and a glossary under Reference that defines each term in one or two plain sentences.

**Implementation notes:**
- `STYLE-GUIDE.md` covers:
  - who it is for;
  - rules 1 to 6 (lead, sentence, mean, paragraph, replaced terms, glossary first-use) with the numbers of A10;
  - the `## Terms` replaced/instead table, taken from the "Today" column of the domain model where an old name is still found in prose (at least `addon`, `add-on` → `resource`; `product spec` → `system spec`);
  - `## Glossary terms`, the list from design.md;
  - the sample markers in short;
  - "name ADRs, not spec numbers".
- `GLOSSARY.md`:
  - a lead;
  - one `## <Term>` per glossary term, with `Also:` aliases where the docs use them and `Home:` for the term's home page (for example the domain-model concept page for System);
  - one or two plain sentences each, which pass the prose rules themselves.
- `sync-docs.mjs`: add `{ src: 'docs/GLOSSARY.md', slug: 'reference/glossary', title: 'Glossary', order: 5 }` and `{ src: 'docs/STYLE-GUIDE.md', slug: 'community/style-guide', title: 'Writing the docs', order: 6 }`.
- `astro.config.mjs`: add `{ label: 'Glossary', slug: 'reference/glossary' }` to the Reference items (keep `reference/performance` there, AC-161.9).

**Done when:** the acceptance tests for AC-225.8 (style guide and glossary content) pass, and `npm run build` in `site/` succeeds with the glossary under Reference.

## d1 to d6 — [pr2] Rewrite to the style bar (one task per page group)

**Files:** see each task's `files`
**Covers:** AC-225.7, AC-225.8
**Goal:** each page says up front who it is for and what the reader gets, in plain language, within the limits. It uses no replaced term and links the first use of each glossary term.

**Implementation notes:**
- Write a lead (at most 2 sentences and 50 words) naming the reader and the outcome.
- Split long sentences and paragraphs. Turn walls of text into lists or tables where that reads faster (the Starlight components themselves come in pr3).
- Replace the replaced terms in prose. Slugs and file names stay.
- Link the first use of each glossary term on the page to its entry, in the link form of the page kind (design.md).
- Keep every sample marker and block as pr1 left it. Keep the tests of spec 161 green. Name ADRs, never spec numbers.

**Done when:** `python scripts/check-docs.py --strict <the task's pages>` reports no problem of any rule, `devbox run test-fast` passes for `test_161_docs.py` and `test_doc_samples_pages.py`, and `python scripts/check-links.py` passes.

## e2 — [pr2] Enforce prose and glossary

**Files:** scripts/check-docs.py, docs/changelog.d/225-reader-pages-read-well.added.md
**Covers:** AC-225.7, AC-225.8
**Goal:** CI fails a page over the limits, a replaced term or an unlinked first use of a glossary term.

**Implementation notes:**
- Remove `prose` and `glossary` from `ADVISORY`.
- Fragment: the style guide, the glossary page, and that check-docs now holds the bar.

**Done when:** `python scripts/check-docs.py` exits 0 with no advisory for these rules, `devbox run test-fast` passes, and `cplat platform pr-check` passes its fragment rule.

## t8 — [pr3] Build tests: third-party requests, copy buttons, contrast

**Files:** site/scripts/check-dist.mjs, site/scripts/contrast.mjs, site/package.json, .github/workflows/ci.yml, .github/workflows/pages.yml
**Covers:** AC-225.10, AC-225.11
**Goal:** a test of the built site fails on an external script, style, font or image URL and on a code block without its copy button or title. A contrast check of the theme's colour settings exists for t10 to pass.

**Implementation notes:**
- `check-dist.mjs`: walk `dist/` with `node:fs` only (no new dependency) and use regex extraction as listed in design.md. The source titles come from the `title="…"` meta of code fences in the synced and hand-written content.
- `contrast.mjs`: `ratio` and `themePairs` as in design.md, exported for `node --test`.
- `package.json`: `"check-dist": "node scripts/check-dist.mjs"`. The `test` script is unchanged (it already runs `tests/*.test.mjs`). No dependency changes, so `package-lock.json` stays untouched.
- `ci.yml` (`site` job) and `pages.yml`: a step `npm run check-dist` after `npm run build`. Keep the pinned actions as they are.

**Done when:** the acceptance tests for AC-225.10 (build test part) and the contrast function of AC-225.11 pass under `npm test`, and `npm run build && npm run check-dist` reports OK on the current site.

## t9 — [pr3] Media rule and recording scrubbing

**Files:** scripts/docmedia.py, scripts/check-docs.py, scripts/scrub-recording.py, docs/media.yml
**Covers:** AC-225.12
**Goal:** the rule `media` of design.md (advisory until e3), the scrub tool, and `docs/media.yml` listing every screenshot and recording that stays.

**Implementation notes:**
- `docmedia.py`: extract images from Markdown and HTML and map `src` to repo paths. Validate `docs/media.yml` and scan cast text (gzip-aware).
- `scrub-recording.py` as in design.md. Its unit tests use a synthetic cast.
- `docs/media.yml` starts with the console screenshots of `docs/console.md` and the landing (`shows: /platform:ui …`, version and date from `git log --diff-filter=A` of each file). Open each one first: one that shows a maintainer account, organisation or home path stops the task as a BLOCKER (design.md, Decisions).
- Every image on reader pages gets alt text. The README logo gets `alt="sdlc-foundry logo"`; README is in l4's files, so note the logo for l4 and do not edit README here.
- Add `media` to `ADVISORY`.

**Done when:** the acceptance tests for AC-225.12 (checker and scrub parts) pass, and `python scripts/check-docs.py` exits 0 (advisory allowed).

## t11 — [pr3] Sync transforms

**Files:** site/scripts/lib.mjs, site/scripts/sync-docs.mjs, site/.gitignore
**Covers:** AC-225.9
**Goal:** pages synced from `docs/` show GitHub alerts as Starlight asides, and steps and tabs regions as Starlight `<Steps>` and `<Tabs>`.

**Implementation notes:**
- `alertsToAsides` and `regionsToMdx` in `lib.mjs` as pure functions, as in design.md. `sync-docs.mjs` applies `alertsToAsides` to every page and `regionsToMdx` to pages with regions, which it writes as `.mdx`. Remove a stale `.md` or `.mdx` of the same slug first.
- MDX escaping covers prose only. Fenced code and inline code stay verbatim. Sample markers become `{/* sample: … */}` so t2's plugin still sees them.
- `site/.gitignore`: add `src/content/docs/get-started.mdx`.

**Done when:** the unit tests of the transforms (`site/tests/*.test.mjs`) pass, and `npm run build` succeeds, with and without regions in the quickstart.

## l2 — [pr3] Landing

**Files:** site/src/content/docs/index.mdx
**Covers:** AC-225.9
**Goal:** a hero with one call to action to the quickstart, and cards to Get started, Concepts, Scenarios and Guides.

**Implementation notes:**
- Keep only the quickstart action in `hero.actions` (`link: /sdlc-foundry/get-started/`). GitHub stays reachable through the header's social link.
- Below the hero add a `<CardGrid>` of four `<LinkCard>`s with the links of design.md, each with a one-line description.
- Fix the scenario link `scenarios/ship-a-system/` to the existing slug `scenarios/ship-a-product/`.
- Keep the prose within pr2's rules. Leave the walkthrough caption to l4.

**Done when:** the acceptance tests for AC-225.9 (landing part) and `test_161_docs.py::test_get_started_leads_with_the_quickstart_ac_161_9` pass, and `python scripts/check-docs.py` exits 0.

## t10 — [pr3] Theme and inline diagrams

**Files:** site/src/styles/custom.css, site/astro.config.mjs, site/src/plugins/rehype-inline-diagrams.mjs
**Covers:** AC-225.10, AC-225.11
**Goal:** a polished light and dark theme whose text, links, code and headings reach the contrast bar, fonts from the site itself, code blocks with copy buttons and titles, and diagrams that take the theme's colours.

**Implementation notes:**
- `custom.css`: literal hex values in both theme blocks for the variables `contrast.mjs` reads, including `--code-fg` and `--code-bg`. Keep the brand indigo and violet, and tune them until `themePairs` passes. Keep `@fontsource-variable/*`, with no font host.
- `astro.config.mjs`: `expressiveCode.styleOverrides.codeBackground` and `codeForeground` as in design.md, the copy button on (the default; do not disable `frames`), and `satteriInlineDiagrams` in `satteri({ hastPlugins: [...] })` next to t2's mdast plugin (Astro 7 with Sätteri has no `markdown.rehypePlugins`).
- `rehype-inline-diagrams.mjs`: for `img` elements whose `src` ends in `/img/diagrams/<name>.svg`, read `docs/img/diagrams/<name>.svg`, strip the XML prolog, and set `role="img"`, `aria-label` (the alt) and `<title>`. Throw on a missing file or an SVG with `<script>` or an external reference.
- No new npm dependency, so the lock file stays untouched.

**Done when:** the acceptance tests for AC-225.11 (contrast of the real `custom.css`, copy button and title) pass, the rehype plugin's unit test passes, and `npm run build && npm run check-dist` is OK.

## l1 — [pr3] Quickstart and local cluster: steps, asides, tabs

**Files:** docs/QUICKSTART.md, site/src/content/docs/get-started/local-cluster.md (removed), site/src/content/docs/get-started/local-cluster.mdx (new), tests/cplat/test_161_docs.py, tests/cplat/test_174_plugin_deps.py
**Covers:** AC-225.9
**Goal:** the numbered steps of both pages render as Starlight steps, prerequisites, warnings and failure hints as asides, and alternative macOS and Linux commands as tabs.

**Implementation notes:**
- Quickstart:
  - wrap numbered step lists in `<!-- steps -->` regions;
  - make prerequisites `> [!NOTE]`, warnings `> [!WARNING]` and failure hints `> [!TIP]`, keeping the `**If …:**` bold text inside (AC-161.6 counts it);
  - put the macOS and Linux alternatives (Docker, devbox install) in `<!-- tabs -->` regions;
  - keep the `## N. … (N minutes)` headings and `**You will see**`.
- `local-cluster.mdx`: the same content with the pr1 markers as `{/* */}`, using `<Steps>`, `:::note`/`:::caution`/`:::tip` and `<Tabs>`/`<TabItem>` directly. The front matter and slug are unchanged.
- `test_161_docs.py` (AC-161.1 page list and the AC-161.10 list) and `test_174_plugin_deps.py` (`PAGES`): change only the path `site/src/content/docs/get-started/local-cluster.md` to `.mdx`. Nothing else in them changes.
- `docsamples_run.py --mode fast` and `check-docs.py --strict` must still pass on both pages.

**Done when:** the acceptance tests for AC-225.9 (quickstart and local-cluster part) pass, `test_161_docs.py` passes, and the built pages contain `sl-steps`, `starlight-aside` and `starlight-tabs`.

## l4 — [pr3] Terminal recordings from a real run

**Files:** site/public/demo/demo-run.cast.gz, docs/img/demo.gif, site/src/components/demo-steps.ts, site/src/components/DemoWalkthrough.astro, site/src/content/docs/get-started/watch-a-run.mdx, site/src/content/docs/index.mdx, README.md, docs/media.yml, record/media.md
**Covers:** AC-225.12
**Goal:** every terminal recording on a reader page comes from one real run, shows only its steps and output, and uses neutral names. Steps that need GitHub are not recorded.

**Implementation notes:**
- Record a real local run in `~/work` with system owner `demo-org`, using `uvx asciinema rec` with an explicit `PS1`:
  - `cplat system new taskboard.yaml --no-github --org demo-org`;
  - `devbox run cluster-up` in the gitops repo;
  - the render and apply;
  - `curl` of the health endpoint;
  - `cplat system status`.
- GitHub steps (`/component:ship` merging, CI) are not recorded. The walkthrough text names them and marks them as manual.
- Scrub with `scripts/scrub-recording.py`. It must exit 0.
- Make the GIF from the same cast (`agg`, run ad hoc, for example `nix run nixpkgs#asciinema-agg`; never committed as a tool).
- `demo-steps.ts`: chapters and times from the new cast. Update `DemoWalkthrough.astro` only where the chapter shape changes.
- `watch-a-run.mdx` and the landing caption: describe the new run (platform version, date, what it shows). Drop the links to the old demo repos and the unattended-GitHub claims the recording no longer shows.
- `README.md`: the new GIF's alt text, and the logo alt text from t9's note.
- `docs/media.yml`: entries for the cast and the GIF. `record/media.md`: the table of `docs/media.yml`.

**Done when:** `python scripts/check-docs.py --strict README.md site/src/content/docs/index.mdx site/src/content/docs/get-started/watch-a-run.mdx` reports no `media` problem, `scrub-recording.py` reports nothing left, and `npm run build` succeeds.

## l3 — [pr3] Four diagrams

**Files:** docs/img/diagrams/{sdlc-loop,gitops-promotion,environments,domain-model}.svg, the four concept pages
**Covers:** AC-225.10
**Goal:** the SDLC loop, GitOps and promotion, environments and domain-model pages each show one diagram of that flow as SVG with alt text, readable in light and dark mode.

**Implementation notes:**
- Hand-written SVG. Refresh `sdlc-map.svg`, `promotion-environments.svg` and `model-system.svg` where they fit.
- Colours only through `dg-*` classes and one internal `<style>` with `var(--sl-color-*, #fallback)`, as in design.md. Use system font stacks, no `<script>`, no external reference, and a `viewBox` with no fixed width.
- Each page: one `![<alt that states what the diagram shows>](/sdlc-foundry/img/diagrams/<name>.svg)` at the point where the flow is explained. `gitops-model.md` replaces its mermaid block with the SVG.
- Keep pr1 markers and pr2 prose rules.

**Done when:** the acceptance tests for AC-225.10 (diagrams part) pass, the built pages contain an inline `<svg role="img" aria-label=…>` each, and `npm run check-dist` and `check-docs.py --strict` on the four pages pass.

## l5 — [pr3] Screenshots from the real run

**Files:** site/public/demo/shots/*.png (7), site/src/content/docs/get-started/watch-a-run.mdx, docs/media.yml, record/media.md
**Covers:** AC-225.12
**Goal:** every screenshot on the watch-a-run page comes from the same real local run, shows neutral names, and is listed with what it shows, the platform version and the date.

**Implementation notes:**
- Take the web UI, API docs, Argo CD, Grafana, Tempo, Loki and k9s screenshots from the l4 run's local cluster, at 1440×900, both components in dev.
- A view that would show a GitHub account or org is not taken (Argo CD's repo URL comes from the local system's `demo-org` owner). Drop the figure if the local run cannot show it truthfully.
- Update the figures' alt text and captions to what each shows.
- Add the `docs/media.yml` entries and regenerate the table in `record/media.md`.

**Done when:** `python scripts/check-docs.py --strict site/src/content/docs/get-started/watch-a-run.mdx` reports no problem, and `npm run build && npm run check-dist` is OK.

## e3 — [pr3] Enforce the media rule

**Files:** scripts/check-docs.py, docs/changelog.d/225-docs-site-look.changed.md
**Covers:** AC-225.9, AC-225.10, AC-225.11, AC-225.12
**Goal:** CI fails an image without alt text or one missing from `docs/media.yml`, and a recording that shows a home path or the maintainer's account.

**Implementation notes:**
- Remove `media` from `ADVISORY` (it is then empty; keep the mechanism for later rules).
- Fragment: steps, asides and tabs on the getting-started pages, the landing cards, the theme-coloured diagrams, the contrast and no-third-party build test, and recordings from a real run.

**Done when:** `python scripts/check-docs.py` exits 0 with no advisory left, `devbox run test-fast` passes, `npm ci && npm test && npm run build && npm run check-dist` passes in `site/` with `package-lock.json` unchanged, and `cplat platform pr-check` passes.
