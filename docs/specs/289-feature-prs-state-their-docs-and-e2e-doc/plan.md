---
spec_id: 289-feature-prs-state-their-docs-and-e2e-doc
shape: platform
spec_hash: c28bb9517ee9
summary: "A feat or breaking PR that changes platform code must change a reader page or carry `Docs: none, <reason>`; one stdlib rule in pr_rules runs in a new CI job (re-run on description edits), pr-check, ci-local, pr open and ship pr (--docs-none); the cluster e2e runs at least 3 read-only doc samples and fails when none ran, and check-docs keeps at least one e2e sample with output"
tasks:
  - id: t1
    title: Reader-page list as a stdlib module and the docs rule in pr_rules
    files: [scripts/cplat/readerpages.py, scripts/cplat/pr_rules.py, tests/cplat/test_pr_rules_docs.py]
    covers: [AC-289.1, AC-289.2, AC-289.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Three read-only e2e doc samples with their output on three guides
    files: [docs/autonomy.md, docs/HOW-IT-WORKS.md, docs/RESOURCES.md]
    covers: [AC-289.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t7
    title: PR template, contributing guide, ADR-074 coverage and changelog fragment
    files: [.github/PULL_REQUEST_TEMPLATE.md, CONTRIBUTING.md, docs/adr/074-a-gate-that-checked-nothing-fails.md, docs/changelog.d/289-feature-prs-state-their-docs.added.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Docs rule in CI (own job, meta runs), pr-check and ci-local
    files: [scripts/check-docs-required.py, .github/workflows/ci.yml, scripts/check-pr-local.py, scripts/cplat/house_rules.py, tests/cplat/test_docs_required_ci.py]
    covers: [AC-289.1, AC-289.2, AC-289.3, AC-289.4]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: pr open and component ship pr refuse before pushing; --docs-none
    files: [scripts/cplat/pr_open.py, scripts/cplat/pr.py, scripts/cplat/ship.py, tests/cplat/test_docs_none_open.py]
    covers: [AC-289.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: Empty e2e sample run fails; check-docs guards e2e samples and their output
    files: [scripts/docsamples.py, scripts/docsamples_run.py, scripts/check-docs.py, tests/e2e/run.sh, tests/cplat/test_docsamples_e2e_guard.py]
    covers: [AC-289.6, AC-289.7, AC-289.8]
    parallel_safe: true
    depends_on: [t1, t5]
    done: true
  - id: t6
    title: /component:ship names --docs-none for a docs refusal
    files: [plugins/component/commands/ship.md, docs/rules/plugins/component/commands/ship.yml, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-289.5]
    parallel_safe: true
    depends_on: [t3]
    done: true
---

# Plan — 289 Feature PRs state their docs and e2e doc samples run

The contract is in [design.md](design.md). Levels: t1, t5, t7 → t2, t3, t4 → t6.

## t1 — Reader-page list as a stdlib module and the docs rule in pr_rules

**Files:** scripts/cplat/readerpages.py, scripts/cplat/pr_rules.py, tests/cplat/test_pr_rules_docs.py
**Covers:** AC-289.1, AC-289.2, AC-289.3
**Goal:** one pure, standard-library function decides the docs verdict and message for every caller, using the reader pages of spec 225 without a YAML package.

**Implementation notes:**
- `readerpages.py`: move `SITE_GENERATED`, `EXCLUDED`, `EXCLUDED_DIRS`, the two sync regexes and `reader_pages(root)` from `scripts/docsamples.py` as they are (stdlib only). Add `SYNC`/`SITE` constants. `docsamples.py` is not touched here; t4 replaces its copy with a re-export.
- `pr_rules.py`: `DOCS_PLACEHOLDER`, `BREAKING_FRAGMENT`, `docs_reason`, `with_docs_line`, `docs_scope`, `reader_paths`, `added_files`, `docs_error`, exactly as in design.md "Contract". Reuse `_SPLIT` and `CODE`.
- `pr_rules.py` must work when loaded by path (CI's `check-*.py`) and when imported under cplat. Load `readerpages` relative to `Path(__file__).parent`, inside `reader_paths` or at import, without needing `scripts/cplat` on `sys.path`.
- HTML comments: remove the closed ones first, then an unclosed `<!--` up to the end of the body, then match the docs line.
- Unit tests: scope (feat with/without scope, `fix(x)!:`, a `fix` with an added `*.breaking.md`, `revert` with `!`, the excluded types, spec-only diffs); docs line variants (case, leading spaces, no reason, `<reason>`, inside a comment, an unclosed comment); `reader_paths` returning `None` without `sync-docs.mjs`; a docs-only change (fragment, spec, ADR) that does not satisfy the rule; `with_docs_line` idempotence and the `ValueError`.

**Done when:** the acceptance tests for the `pr_rules` functions of AC-289.1–3 pass, the new unit tests pass, and `python3 -c` loading `pr_rules.py` by path with `-I` (no site packages) imports cleanly.

## t5 — Three read-only e2e doc samples with their output on three guides

**Files:** docs/autonomy.md, docs/HOW-IT-WORKS.md, docs/RESOURCES.md
**Covers:** AC-289.6
**Goal:** the reader pages carry at least 3 `e2e` shell or console blocks on at least 2 pages. Each one shows output that the runner compares, so the cluster e2e's doc step runs real samples against its system.

**Implementation notes:**
- Add a short block with its output under the slash command each page already describes (A8). `docs/autonomy.md` gets `cplat system autonomy show` (near the `/system:autonomy show` list), `docs/HOW-IT-WORKS.md` gets `cplat system status` (near the "Overview: `/system:status`" line) and `docs/RESOURCES.md` gets `cplat model show` (near the `autoscaling` property it explains). Use a `console` block (`$ ` lines plus output) or a bash block followed by `<!-- sample: output -->`. Mark each block `<!-- sample: e2e -->`.
- The commands must be read-only and run in the e2e's gitops checkout (the runner's default cwd `$work/e2e-gitops`) after the uncommitted staging promotion. They must not need a clean tree or a kube context. If one of the three does, swap in another read-only command the page describes, keeping ≥3 blocks on ≥2 pages.
- Take the output from a real run against the e2e system (`E2E_PART=core bash tests/e2e/run.sh` locally, or the command run in the `e2e-gitops` checkout it leaves). Write `...` for lines that vary (pins, ages, counts) and keep at least one stable line per block. If the shown output names a system other than `e2e`, add `<!-- sample-system: <name> -->` to the page so the runner substitutes it.
- The pages stay within the reader-page rules (prose, glossary, no spec numbers, code-refs): run `uv run --with-requirements requirements-test.txt python scripts/check-docs.py`.

**Done when:** `check-docs.py` passes, `python3 scripts/docsamples.py list --marker e2e` lists ≥3 blocks on ≥2 pages, and the cluster e2e's doc step passes with them (acceptance test of AC-289.6; the PR's e2e run is the final arbiter).

## t7 — PR template, contributing guide, ADR-074 coverage and changelog fragment

**Files:** .github/PULL_REQUEST_TEMPLATE.md, CONTRIBUTING.md, docs/adr/074-a-gate-that-checked-nothing-fails.md, docs/changelog.d/289-feature-prs-state-their-docs.added.md
**Covers:** —
**Goal:** contributors see the docs decision where they write a PR, and the empty-run rule of the doc sample step is recorded in ADR-074.

**Implementation notes:**
- Template: a `## Docs` section. It says that a `feat` or breaking change to platform code either changes a reader page or carries one line `Docs: none, <reason>`. Show that line **inside** the HTML comment, so an untouched template never counts (AC-289.2).
- CONTRIBUTING.md, "Pull request rules": one bullet. It covers the scope, both ways out, that no label skips the rule, that CI re-checks an edited description without a new commit, and `--docs-none "<reason>"` for `cplat pr open` / `cplat component ship pr`.
- ADR-074: append a dated amendment section (spec 289). The cluster e2e's doc sample step is covered: `doc samples: checked nothing: no \`e2e\` sample ran - …`. `check-docs.py` keeps at least one shell or console `e2e` sample, because docs-only PRs start no cluster e2e. Keep the accepted text above it unchanged.
- Fragment (format in `docs/changelog.d/README.md`): feature PRs state their docs decision; `--docs-none`; the e2e runs doc samples and fails when none ran; the `component` plugin version from t6.

**Done when:** `python3 scripts/check-links.py` and `devbox run validate` pass, and `cplat platform pr-check` accepts the fragment's name and form.

## t2 — Docs rule in CI (own job, meta runs), pr-check and ci-local

**Files:** scripts/check-docs-required.py, .github/workflows/ci.yml, scripts/check-pr-local.py, scripts/cplat/house_rules.py, tests/cplat/test_docs_required_ci.py
**Covers:** AC-289.1, AC-289.2, AC-289.3, AC-289.4
**Goal:** CI, `cplat platform pr-check` and `devbox run ci` give the same verdict and the same `ERROR: docs: …` line. A description edit gets a fresh CI verdict that `ci-success` follows.

**Implementation notes:**
- `scripts/check-docs-required.py`: load `pr_rules.py` by path as `check-spec-required.py` does. Read `PR_TITLE`, `PR_BODY`, `BASE_SHA`, `HEAD_SHA`. Without `site/scripts/sync-docs.mjs`, print the error line from design.md and exit 1. Otherwise print `ERROR: <docs_error>` and exit 1, or `OK: docs rule satisfied` and exit 0.
- `ci.yml`: add job `docs-required` as in design.md. It has no meta-event `if:` and uses the same pinned checkout SHA with `fetch-depth: 0` and `permissions: contents: read`. Add it to `ci-success.needs`. Set `OWN_JOBS: spec-required,pr-title,docs-required,ci-success`. Update the comment that lists the jobs a meta run re-checks.
- `house_rules.py`: `"docs"` in `RULES` after `spec-required`. In `check()`, append the `docs_error` string as is (it already starts with `docs:`), using `changed`/`added` and `pr_rules.reader_paths(repo)`. Name `docs` in the OK line and the module docstring. `PR_OPEN_RULES` is unchanged.
- `check-pr-local.py`: the docs rule after the spec rule, with the output lines from design.md and the "skipped" line when there is no PR.
- Unit tests: the CI script through `subprocess` with env in a temporary git repo that has a `sync-docs.mjs`. Cover the missing-config error. Compare the CI line with `cplat platform pr-check`'s line for the same title, body and diff. A structural check of `ci.yml`: the job exists, it is in `ci-success.needs` and in `OWN_JOBS`, and it is not gated on the event action. Run `python3 scripts/pin-actions.py --check` and actionlint on `ci.yml`.

**Done when:** the acceptance tests of AC-289.1–4 pass, the unit tests pass, and the `validate-shapes` steps for workflows (`pin-actions --check`, actionlint) pass locally.

## t3 — pr open and component ship pr refuse before pushing; --docs-none

**Files:** scripts/cplat/pr_open.py, scripts/cplat/pr.py, scripts/cplat/ship.py, tests/cplat/test_docs_none_open.py
**Covers:** AC-289.5
**Goal:** in the platform repo, both PR commands refuse an in-scope PR without a reader page or docs line before anything is committed or pushed. They print the AC-289.1 message and the option. A re-run with `--docs-none "<reason>"` opens the PR with the docs line exactly once. There is no escalation and no question.

**Implementation notes:**
- `pr.py`: `--docs-none REASON` on `pr open`; pass it into `Opts.docs_none`.
- `pr_open.py`: in the platform branch, before `_closes`, apply `with_docs_line` to the staged body (a `ValueError` becomes `Refused`). After the spec rule, run `docs_error` with branch files + `_uncommitted`, and added = `pr_rules.added_files` + a new helper `_uncommitted_added` (`git status --porcelain --untracked-files=all`, status `A`/`??`). Refuse with the hint from design.md. Outside the platform repo, give the `--docs-none ignored` note.
- `ship.py`: add `DocsRefused(PlatformError)` with `exit_code = 2`, the `--docs-none` option on the `pr` subparser and the `open_pr(..., docs_none=None)` parameter. Move `original_body = body` to right after the `_fill_closes` block. Apply `with_docs_line`, then run `docs_error` right after `spec_error`, before `run_ci` and `git push`. Update the module usage line.
- No `escalate()` call on either path; the ship state's phase stays unchanged.
- Unit tests: use the fake-`gh`/git fixtures of `tests/cplat/test_ship_pr_126.py` (reuse their patterns; do not edit that file), with a `site/scripts/sync-docs.mjs` in the fixture repo. Cover: the refusal leaves nothing committed or pushed and exit 2; a re-run with the option gives a body with one docs line; a re-run twice still gives one line; an empty reason or `<reason>` is refused; outside the platform repo the note appears and the body is unchanged.

**Done when:** the acceptance tests of AC-289.5 pass and the new unit tests pass. The existing `tests/cplat/test_ship_pr_126.py` and `test_175_ship_pr_closes.py` still pass unchanged, because their fixture repos have no `sync-docs.mjs`.

## t4 — Empty e2e sample run fails; check-docs guards e2e samples and their output

**Files:** scripts/docsamples.py, scripts/docsamples_run.py, scripts/check-docs.py, tests/e2e/run.sh, tests/cplat/test_docsamples_e2e_guard.py
**Covers:** AC-289.6, AC-289.7, AC-289.8
**Goal:** a cluster e2e whose doc step ran 0 samples fails with an ADR-074 line, and a docs-only PR cannot remove the last `e2e` sample or its output without the docs check failing.

**Implementation notes:**
- `docsamples.py`: remove its own copy of the reader-page list and re-export `reader_pages`, `SITE_GENERATED`, `EXCLUDED`, `EXCLUDED_DIRS` from `readerpages` (put `scripts/cplat` on `sys.path` at the top). Extend `check_samples` with the e2e output rule and add `e2e_coverage(pages)`, with the messages from design.md. A YAML `e2e` block does not count for coverage.
- `check-docs.py`: whole-site rule `e2e-samples` next to `nav`/`identity` (only without page arguments, not advisory). Mention it in the module docstring.
- `docsamples_run.py`: in `--mode e2e`, when `ran == 0`, print the `doc samples: checked nothing: …` line before the count line and exit 1. `fast` is unchanged. Update the docstring.
- `run.sh`: on failure, `fail` with the `checked nothing` line if the log has one, else the current `doc block <FAIL line>` (keep the literal `fail "doc block `). `bash -n` must pass.
- Unit tests: `run_samples`-style subprocess tests for `e2e` with 0 blocks (exit 1, the message, the last line `doc blocks: 0 run, 0 failed`); `fast` with 0 blocks (exit 0); `check_samples` on an e2e block with no output, with only `...`, and with console output; `e2e_coverage` with none, YAML-only and one console block.
- Depends on t5: the coverage rule fails on today's pages (no `e2e` block), so it can land only after the samples.

**Done when:** the acceptance tests of AC-289.6 (static part), AC-289.7 and AC-289.8 pass, the unit tests pass, `tests/cplat/test_225_doc_samples.py` still passes, and `check-docs.py` passes on the repo.

## t6 — /component:ship names --docs-none for a docs refusal

**Files:** plugins/component/commands/ship.md, docs/rules/plugins/component/commands/ship.yml, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-289.5
**Goal:** an unattended `/component:ship` in the platform repo corrects a `docs:` refusal of `cplat component ship pr` itself. Without the clause it would start a diagnose agent.

**Implementation notes:**
- Phase `pr`, step 2: extend `(platform repo: \`--no-spec\`)` so that a `docs:` refusal is answered with `--docs-none '<why no reader page changes>'` or a guide edit through the coder. Give the reason clause the register needs.
- The file's byte count must not grow (rule 6 of `docs/rules/README.md`). Tighten a sentence of the same step, for example the Summary sentence, to pay for the clause.
- If `cplat platform rules check --only plugins/component/commands/ship.md` reports the clause as a rule, add a `practice` entry with the next free `R<n>` and `source: spec 289`.
- Bump the `component` plugin minor version in `plugin.json` and its `marketplace.json` entry.

**Done when:** `cplat platform rules check`, `devbox run validate` and `cplat platform pr-check` (rules, rules-baseline, validate) pass, and the acceptance test of AC-289.5 that reads the prompt (if any) passes.
