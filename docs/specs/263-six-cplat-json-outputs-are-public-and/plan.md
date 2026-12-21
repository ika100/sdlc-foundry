---
spec_id: 263-six-cplat-json-outputs-are-public-and
shape: platform
spec_hash: 378efc208a8d
summary: docs/JSON-OUTPUTS.md documents six cplat --json outputs as public; a pytest check compares fixture outputs and the latest release's page with it, and pr-check's json-schema rule wants a fragment for a raised schema
tasks:
  - id: t1
    title: json_outputs module (parse the page, check a document, compare pages, baseline, house-rule problems)
    files: [scripts/cplat/json_outputs.py, tests/cplat/test_json_outputs_unit.py]
    covers: [AC-263.3, AC-263.4, AC-263.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Fixture documents of the six outputs
    files: [tests/cplat/support_json_outputs.py]
    covers: [AC-263.3, AC-263.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: The page, the check, and publishing the page
    files: [docs/JSON-OUTPUTS.md, tests/cplat/test_json_outputs_contract.py, site/scripts/sync-docs.mjs, site/astro.config.mjs, docs/dispatch.md, docs/changelog.d/263-public-json-outputs.added.md]
    covers: [AC-263.1, AC-263.2, AC-263.3, AC-263.4, AC-263.6]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: House rule json-schema in pr-check and cplat pr open
    files: [scripts/cplat/house_rules.py]
    covers: [AC-263.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

## t1 — json_outputs module (parse the page, check a document, compare pages, baseline, house-rule problems)

**Files:** scripts/cplat/json_outputs.py, tests/cplat/test_json_outputs_unit.py
**Covers:** AC-263.3, AC-263.4, AC-263.5
**Goal:** the pure logic behind the check and the house rule, exactly as design.md, Contract, "`scripts/cplat/json_outputs.py`" specifies. It covers the page grammar, the types, the three Null values, opaque fields, the problem strings, comparison with the baseline, and the fragment match.

**Implementation notes:**
- `parse_page`: find the six `## \`<name>\`` headings. Read the `Schema: <n>` line, then the table rows of that section until the next `## `. Raise `PageError` (with the line number) on a non-matching row inside a table, a missing `Schema:`, a duplicate path, or a child row without its parent row. An empty text gives `{}`.
- Path walk: split on `.`. A segment ending in `[]` steps into every item. `check_output` keeps at most one problem per path, reports a missing parent once, and does not check the children of a null parent or the items of an empty array.
- Types: `bool` is never `integer` or `number`; the `actual type` in a message uses the TYPES words or `null`.
- `schema` mismatch line: `<name>: schema: the page names <n>, the output carries <m>`.
- `compare`: an output missing from `new` counts as not raised. A change of the Null column to `no` is not reported.
- `latest_release`/`page_at`: `git -C <repo> describe --tags --abbrev=0 --match v* HEAD` and `git -C <repo> show <ref>:docs/JSON-OUTPUTS.md`. A non-zero exit returns None. Never raise.
- `schema_problems(repo)`: as the contract says. Fragments come from `platrelease_changelog.read_fragments(repo)` (the unreleased ones at HEAD). An unparsable baseline is empty; an unparsable current page is one problem line.
- Module docstring: the public API in the house style, and a pointer to `docs/JSON-OUTPUTS.md`.
- Unit tests in `tests/cplat/test_json_outputs_unit.py` cover: the row grammar and each `PageError`; the `bool`/`integer` distinction; `absent` versus `yes`; no child check under a null parent or in an empty list; `reached`; `names_raise` case handling; `schema_problems` in a tmp git repo with a tag (raised without a fragment, raised with one, no tag, no page).

**Done when:** the spec 263 acceptance tests for the module's behaviour (the AC-263.3 and AC-263.4 problem lines, the AC-263.5 fragment rule) pass, and `devbox run test-fast -- tests/cplat/test_json_outputs_unit.py` passes.

## t2 — Fixture documents of the six outputs

**Files:** tests/cplat/support_json_outputs.py
**Covers:** AC-263.3, AC-263.6
**Goal:** `documents(tmp_path, monkeypatch) -> dict[str, list[dict]]`, keyed by the six output names (the strings of `json_outputs.OUTPUTS`, written out here because t1 runs in parallel). Each document is built by the real producer from isolated fixture inputs, so the check sees what the commands print.

**Implementation notes:**
- Isolate the state: `XDG_STATE_HOME`, `XDG_CONFIG_HOME` and `HOME` under `tmp_path`. Fix the time (`dispatch_state.now`, `runs.utcnow`), replace `runs._safe_buffer`, the run store (`runs.store_status`/`runs.open_store` or `runlist._store`) and every `gh` (`needs.gh`, `core.run` for `gh`). No network, no real `gh`.
- `cplat next --json`: run `nextcmd.main(["--repo-dir", repo, "--json"])` through `support_192.World` with a draft, a running row and an unavailable source; parse stdout.
- `cplat needs --json`: `needs.collect_repo` (a repo with `.platform/dispatch.yml`), with a draft, an escalated run, a triage issue and a dispatcher `stuck` item. Also `needs.collect` on a minimal system repo when that is the only way to fill `issues` and `releases`. Otherwise give those lists non-empty fixture answers via `gh`.
- `cplat dispatch status --json`: `dispatch_view.status_doc`, with a running unit (pr set), a paused unit (`paused_at`), queue, held and an escalated unit today. Use mode plan with a fresh usage reading (so `plan.origin` is non-null) and a release hold.
- `cplat dispatch plan --json`: `dispatch_view.plan_doc` once in mode plan (with `roadmap_text`, a ready and a held candidate, and an unavailable source) and once in mode cost.
- `cplat dispatch report --json`: `dispatch_view.report_doc` with a delivered, an escalated and a held entry on one day.
- `cplat runs --json`: `runlist.collect` with one active record (escalation, budget, activity, PR, shape) and one done record in the local state.
- Model the inputs on `tests/cplat/test_dispatch_view.py`, `test_124_needs.py`, `test_runlist.py`, `support_192.py`. Import them; do not edit them.
- Docstring: together, the documents of each output reach every field the page lists with a non-null value (the coverage guard of the check); a new page row needs a fixture that reaches it.

**Done when:** `documents()` returns six non-empty lists whose documents each carry `"schema": 1`, and `dispatch status` and `dispatch plan` documents carry a non-null `plan.origin`. The spec 263 acceptance tests of AC-263.6 that only need the documents pass.

## t3 — The page, the check, and publishing the page

**Files:** docs/JSON-OUTPUTS.md, tests/cplat/test_json_outputs_contract.py, site/scripts/sync-docs.mjs, site/astro.config.mjs, docs/dispatch.md, docs/changelog.d/263-public-json-outputs.added.md
**Covers:** AC-263.1, AC-263.2, AC-263.3, AC-263.4, AC-263.6
**Goal:** write the page in the exact format of design.md, Contract, "The page". Write the check that holds the six outputs and the latest release's page to it, and publish the page on the site.

**Implementation notes:**
- `docs/JSON-OUTPUTS.md`: intro; `## Rules` with the five bullets of the contract (AC-263.2 wording); then the six sections in order, each with `Schema: 1`, one sentence, and the table. List `schema` and every top-level key. List nested fields from the producers, opaque only where the contract's table says. Each meaning is one line. `plan.origin` appears in both dispatch sections. No spec numbers outside a closing `## Background`.
- `tests/cplat/test_json_outputs_contract.py`: as the contract's "The check" section says. The page names exactly `OUTPUTS`, and every meaning is non-empty. Per output, `check_output` is empty for every fixture document and `reached == set(fields)`. The comparison with `page_at(latest_release)` is empty, and the test skips visibly without a tag.
- `site/scripts/sync-docs.mjs`: add `{ src: 'docs/JSON-OUTPUTS.md', slug: 'reference/json-outputs', title: 'Public JSON outputs of cplat', label: 'Public JSON outputs', order: 21 }`.
- `site/astro.config.mjs`: add `{ label: 'Public JSON outputs', slug: 'reference/json-outputs' }` after "The cplat CLI".
- `docs/dispatch.md`: one sentence at the dispatcher's `--json` commands linking to the page; the outputs other tools may read are listed there.
- Changelog fragment (format: `docs/changelog.d/README.md`): six `cplat --json` outputs are public, documented on the new page, and checked.
- Run `uv run --with-requirements requirements-test.txt python scripts/check-docs.py docs/JSON-OUTPUTS.md docs/dispatch.md` and `python3 scripts/check-links.py`. Fix the prose and glossary findings on the page.

**Done when:** the spec 263 acceptance tests of AC-263.1, AC-263.2, AC-263.3, AC-263.4 and AC-263.6 pass. `tests/cplat/test_json_outputs_contract.py`, `scripts/check-docs.py` and `scripts/check-links.py` pass, and the site builds (`cd site && npm ci && npm run build`).

## t4 — House rule json-schema in pr-check and cplat pr open

**Files:** scripts/cplat/house_rules.py
**Covers:** AC-263.5
**Goal:** `cplat platform pr-check` (and `cplat pr open` through `PR_OPEN_RULES`) fails when the page raises an output's schema number above the latest release's and no unreleased changelog fragment names that output and its new number. See design.md, Contract, "The house rule".

**Implementation notes:**
- `RULES` and `PR_OPEN_RULES` gain `"json-schema"`.
- In `check()`: `if "json-schema" in rules and (repo / json_outputs.PAGE).is_file(): problems.extend(json_outputs.schema_problems(repo))`.
- In `main()`, the `OK:` line appends `, json-schema` before the closing parenthesis only when the page exists. The exact line of `tests/cplat/test_168_rules_retire_gate.py` (no page in its repo) stays unchanged; do not edit that test.
- Module docstring: name the rule and the page.

**Done when:** the spec 263 acceptance tests of AC-263.5 pass, and `tests/cplat/test_150_pr_check.py`, `test_168_rules_retire_gate.py`, `test_180_rules_baseline_prcheck.py` and `test_223_fix_causes.py` still pass.
