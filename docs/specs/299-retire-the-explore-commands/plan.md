---
spec_id: 299-retire-the-explore-commands
shape: platform
spec_hash: 4f9a988ce767
summary: Retire /component:explore and /system:explore as one-line tombstones; remove cplat explore, spec new --explored, spec discard, the explore-stop benchmark and the retro Explore section; spec related, notes for the architect and the needs-exploring triage class stay
tasks:
  - id: t1
    title: Reader pages and the diagram stop presenting explore
    files: [docs/ADOPTING.md, docs/AGENTS.md, docs/DOMAIN-MODEL.md, docs/USER-JOURNEY.md, docs/spec-documents.md, docs/img/spec-documents.svg, site/src/content/docs/compare.md, site/src/content/docs/concepts/domain-model.md]
    covers: [AC-299.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The retro loses its Explore section
    files: [scripts/cplat/retro.py, scripts/cplat/retro_report.py, scripts/cplat/retro_explore.py, tests/cplat/test_188_retro.py]
    covers: [AC-299.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Remove the explore-stop benchmark workflow
    files: [scripts/cplat/benchmark/tasks.json, scripts/cplat/runs.py, scripts/cplat/runs_bench.py, tests/cplat/test_188_explore_stop.py, tests/cplat/test_190_prompts_benchmark.py]
    covers: [AC-299.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Triage says needs-exploring stays open, next step nothing
    files: [scripts/cplat/triage_act.py, scripts/cplat/triage_view.py, tests/cplat/test_176_act.py, tests/cplat/test_176_view.py]
    covers: [AC-299.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: ADR-107 retired, the breaking fragment, the superseded criteria
    files: [docs/adr/107-explore-hands-its-decisions-to-the-spec-inline.md, docs/adr/README.md, docs/changelog.d/299-retire-the-explore-commands.breaking.md, docs/specs/188-explore-a-feature-before-its-spec-is/spec.md, docs/specs/274-the-4-x-commands-and-migration-are/spec.md]
    covers: [AC-299.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: The two explore commands become tombstones; plugin versions; docs check reads moved-to
    files: [plugins/component/commands/explore.md, plugins/system/commands/explore.md, plugins/component/README.md, plugins/system/README.md, plugins/issue/README.md, docs/rules/plugins/component/commands/explore.yml, docs/rules/plugins/system/commands/explore.yml, plugins/component/.claude-plugin/plugin.json, plugins/system/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, plugins/issue/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, scripts/check-docs.py, tests/cplat/test_plugins_114.py, tests/cplat/test_274_4x_removed.py, tests/cplat/test_284_data_rule.py, tests/cplat/test_188_prompts.py]
    covers: [AC-299.1, AC-299.2, AC-299.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: Spec commands, product-manager, format reference and triage prompt without explore
    files: [plugins/component/commands/spec.md, plugins/system/commands/spec.md, plugins/svc/agents/product-manager.md, plugins/svc/skills/spec-format/references/spec.md, plugins/issue/commands/triage.md, docs/rules/plugins/component/commands/spec.yml, docs/rules/plugins/system/commands/spec.yml, docs/rules/plugins/svc/agents/product-manager.yml, docs/rules/plugins/svc/skills/spec-format/references/spec.yml, docs/rules/plugins/issue/commands/triage.yml, tests/cplat/test_176_prompt.py, tests/cplat/test_188_prompts.py]
    covers: [AC-299.3, AC-299.4, AC-299.7, AC-299.8]
    parallel_safe: true
    depends_on: [t6]
    done: true
  - id: t8
    title: cplat explore retired, spec new --explored and spec discard gone, spec related kept
    files: [scripts/cplat/cplat.py, scripts/cplat/explore.py, scripts/cplat/spec_related.py, scripts/cplat/spec.py, scripts/cplat/spec_discard.py, scripts/cplat/taintrules.py, tests/cplat/test_188_explore_context.py, tests/cplat/test_188_spec_cli.py, tests/cplat/test_spec_related.py]
    covers: [AC-299.5, AC-299.6, AC-299.7]
    parallel_safe: true
    depends_on: [t7]
    done: true
---

# Plan — 299 Retire the explore commands

Levels: t1, t2, t3, t4, t5 run in parallel; then t6 (the docs check flags a page that names a tombstone, so t1 first); then t7 (shares `tests/cplat/test_188_prompts.py` with t6 and relies on its version bumps); then t8 (`cplat platform rules check` resolves what a prompt names, so the prompts stop naming `cplat explore`, `--explored` and `cplat spec discard` first). The contract, the exact texts and the superseded-criteria map are in [design.md](design.md). Approving the spec approved deleting frozen tests that test only the retired parts and changing the others where they name explore (A9); the PR body lists every frozen test changed or deleted.

## t1 — Reader pages and the diagram stop presenting explore

**Files:** `docs/ADOPTING.md`, `docs/AGENTS.md`, `docs/DOMAIN-MODEL.md`, `docs/USER-JOURNEY.md`, `docs/spec-documents.md`, `docs/img/spec-documents.svg`, `site/src/content/docs/compare.md`, `site/src/content/docs/concepts/domain-model.md`
**Covers:** AC-299.8
**Goal:** no reader page, diagram or command list presents an explore command as usable.

**Implementation notes:**
- `ADOPTING.md` lines 165–166 and the two command tables of `DOMAIN-MODEL.md` (`system`, `component` rows) and `site/.../concepts/domain-model.md`: drop `explore`.
- `AGENTS.md` line 137: replace the paragraph with one sentence: a person can talk a topic through in the chat and then run `/component:spec` (`/system:spec`); there is no separate step before the spec.
- `USER-JOURNEY.md` line 337: a request that is too open gets an open question whose suggested answer is its most likely reading.
- `spec-documents.md` step 1: drop the exploration and the explore link. `spec-documents.svg`: the "Exploration (optional)" card becomes "Conversation (optional)", tag `person`, text "Talk the topic through in the chat, then run /component:spec with what you decided." (three lines of the same width); the "Existing specs and ADRs" card says the specs are matched to the topic by `cplat spec related`. Keep every coordinate.
- `site/.../compare.md` lines 64 and 83: requirements is **L3** `spec`; "Yes: spec is a dialogue".
- Do not touch `docs/PERFORMANCE.md`, `docs/CHANGELOG.md`, `docs/backlog.md` or the Grafana "Explore" pages (non-goal, other meaning).

**Done when:** `uv run --with-requirements requirements-test.txt python scripts/check-docs.py` passes, `git grep -n -E "/(component|system):explore|DECIDED"` finds nothing in these files, and `devbox run test-fast` passes.

## t2 — The retro loses its Explore section

**Files:** `scripts/cplat/retro.py`, `scripts/cplat/retro_report.py`, `scripts/cplat/retro_explore.py` (deleted), `tests/cplat/test_188_retro.py` (deleted)
**Covers:** AC-299.6
**Goal:** the weekly retro report has no Explore section and no explore kill rule.

**Implementation notes:**
- `retro.py`: drop `import retro_explore`, the `until`/`changelog`/`explore` lines that only fed it, and `explore=explore` in the `build` call.
- `retro_report.py`: drop the `explore` parameter of `build`, the `rep["explore"]` key and the render branch (lines 463–464, 560–562); an old `report.json` with an `explore` key renders without it.
- Delete `retro_explore.py` and `tests/cplat/test_188_retro.py` (A9: it tests only the retired section).

**Done when:** the AC-299.6 retro acceptance tests pass, plus `devbox run test-fast`.

## t3 — Remove the explore-stop benchmark workflow

**Files:** `scripts/cplat/benchmark/tasks.json`, `scripts/cplat/runs.py`, `scripts/cplat/runs_bench.py`, `tests/cplat/test_188_explore_stop.py` (deleted), `tests/cplat/test_190_prompts_benchmark.py`
**Covers:** AC-299.5
**Goal:** `cplat platform runs benchmark explore-stop` is the normal argparse usage error with exit 2 and starts nothing.

**Implementation notes:**
- `tasks.json`: delete the `explore-stop` workflow. `runs_bench.py`: drop it from `EXPECTED`, the `workflow` choices, the result check (line 177ff.) and the docstrings at lines 227 and 419. `runs.py`: drop it from the usage line.
- Delete `test_188_explore_stop.py` (A9). `test_190_prompts_benchmark.py`: reword the docstring that cites "the explore-stop tests" (no assertion changes).
- If a benchmark test counts the workflows of `tasks.json`, lower its expectation by one and list it in the PR body.

**Done when:** the AC-299.5 benchmark acceptance test passes, plus `devbox run test-fast`.

## t4 — Triage says needs-exploring stays open, next step nothing

**Files:** `scripts/cplat/triage_act.py`, `scripts/cplat/triage_view.py`, `tests/cplat/test_176_act.py`, `tests/cplat/test_176_view.py`
**Covers:** AC-299.4
**Goal:** overview, confirmation and result say "too open to spec, stays open"; the next step is `nothing`; no explore command is named or offered.

**Implementation notes:**
- `triage_view.ACTION` and `PLAN`, `triage_act.DONE_TEXT`: the texts of the design's table.
- `triage_act._next`: delete the `explorer` block, so the row falls into `nothing`. `_choice`: delete the explore branch. `render`: `startswith(("approve", "explore"))` becomes `startswith("approve")`.
- The no-call path for `needs-exploring` in `act` (lines 168, 184–186) stays unchanged: no label, no comment, no close.
- `test_176_act.py`: `test_a_row_to_explore_names_the_command_for_the_person_ac_176_15` expects the `nothing` item and the default choice (rename it accordingly). `test_176_view.py` line 277: the new PLAN text.

**Done when:** the AC-299.4 triage acceptance tests pass, plus `devbox run test-fast`.

## t5 — ADR-107 retired, the breaking fragment, the superseded criteria

**Files:** `docs/adr/107-explore-hands-its-decisions-to-the-spec-inline.md`, `docs/adr/README.md`, `docs/changelog.d/299-retire-the-explore-commands.breaking.md` (new), `docs/specs/188-explore-a-feature-before-its-spec-is/spec.md`, `docs/specs/274-the-4-x-commands-and-migration-are/spec.md`
**Covers:** AC-299.8
**Goal:** the records say explore is retired, with its figures, and what replaces each removed part.

**Implementation notes:**
- ADR-107: the Status line and a `## Retired (spec 299)` section as the design's ADR-107 paragraph gives. `docs/adr/README.md` row 107: "Retired in 7.0 (spec 299): …".
- Fragment: follow `docs/changelog.d/README.md`; content as the design's fragment list, every removed command and flag of AC-299.5 with its replacement or "no replacement".
- Spec 188: strike all twelve criteria with the design's map (`- ~~**AC-188.n**~~ superseded by AC-299.m on <date>: <old text>`), one Changelog line; status unchanged. Spec 274: strike AC-274.1 the same way, one Changelog line.

**Done when:** `cplat spec check` passes for 188, 274 and 299, the AC-299.8 record tests pass, plus `devbox run test-fast`.

## t6 — The two explore commands become tombstones; plugin versions; docs check reads moved-to

**Files:** `plugins/component/commands/explore.md`, `plugins/system/commands/explore.md`, `plugins/component/README.md`, `plugins/system/README.md`, `plugins/issue/README.md`, `docs/rules/plugins/component/commands/explore.yml` (deleted), `docs/rules/plugins/system/commands/explore.yml` (deleted), `plugins/{component,system,svc,issue}/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `scripts/check-docs.py`, `tests/cplat/test_plugins_114.py`, `tests/cplat/test_274_4x_removed.py`, `tests/cplat/test_284_data_rule.py`, `tests/cplat/test_188_prompts.py`
**Covers:** AC-299.1, AC-299.2, AC-299.8
**Goal:** both commands answer one line and do nothing; the marketplace holds exactly these two tombstones; the docs check knows them.

**Implementation notes:**
- Write both tombstones byte for byte as the design's Contract gives. Delete their two register files (a tombstone has no rules). If `cplat platform rules check` classifies the tombstone's sentence as a rule, keep the file with one entry for it instead.
- READMEs: drop the explore rows of `component` and `system` and the "(then `/component:explore #<issue>`)" part of the `issue` row.
- Versions in `plugin.json` and `marketplace.json`: `component` and `system` a new major, `svc` minor, `issue` patch, from what `main` holds (design, Versions); t7's prompt changes ride on these bumps.
- `check-docs.py`: `commands()` marks a tombstone by `promptrules.is_tombstone(text)` (the `moved-to:` key); the problem text becomes `<name> is a tombstone`; update the docstring.
- Tests (A9): `test_plugins_114.py` `WORKING` drops `explore` from `system` and `component`. `test_274_4x_removed.py`: delete `test_no_plugin_contains_a_tombstone_command_ac_274_1` (superseded by AC-299.2) and reword the "no tombstone command" comment. `test_284_data_rule.py`: drop the two explore prompts from `POINTING`. `test_188_prompts.py`: delete the tests of the explore prompts themselves (AC-188.1 allowed tools and writes nothing, AC-188.3, AC-188.4 hand-over, AC-188.11 person-only and the allowlist test, AC-188.12 register files and rules check).

**Done when:** the AC-299.1 and AC-299.2 acceptance tests pass, and `python3 scripts/check-plugin-deps.py`, `uv run --with-requirements requirements-test.txt python scripts/check-docs.py`, `cplat platform rules check`, `devbox run validate` and `devbox run test-fast` pass.

## t7 — Spec commands, product-manager, format reference and triage prompt without explore

**Files:** `plugins/component/commands/spec.md`, `plugins/system/commands/spec.md`, `plugins/svc/agents/product-manager.md`, `plugins/svc/skills/spec-format/references/spec.md`, `plugins/issue/commands/triage.md`, `docs/rules/plugins/component/commands/spec.yml`, `docs/rules/plugins/system/commands/spec.yml`, `docs/rules/plugins/svc/agents/product-manager.yml`, `docs/rules/plugins/svc/skills/spec-format/references/spec.yml`, `docs/rules/plugins/issue/commands/triage.yml`, `tests/cplat/test_176_prompt.py`, `tests/cplat/test_188_prompts.py`
**Covers:** AC-299.3, AC-299.4, AC-299.7, AC-299.8
**Goal:** an ambiguous request is a normal open question with the most likely reading recommended; no prompt names an explore command, `explore first`, `DECIDED:`, `--explored`, `cplat explore` or `cplat spec discard`; the prompts are at least 6,000 bytes smaller.

**Implementation notes:**
- `component/commands/spec.md`: B.1 drops the `--explored` clause; B.2 drops the `DECIDED:`/`cplat explore context` sentence (the brief is `cplat spec related "<title>"`); Q.1 drops the `explore first` sentence. `system/commands/spec.md`: the same in B.1, B.2 and Q.
- `product-manager.md`: rule 3(d) sentence as the design gives; delete rule 3a.
- `spec-format/references/spec.md`: delete the `explored:` front-matter line; the Notes bullet says "non-binding hints from the request, no criteria and not in the hash …" and drops the `(decided in explore)` sentence. Keep the `## Notes for the architect` heading (AC-299.7 guard).
- `triage.md` step 5: the design's `needs-exploring` line.
- Register files: update each entry whose `text` quotes a changed sentence; drop entries of deleted sentences.
- Tests (A9): `test_176_prompt.py` `…keeps_the_explore_hand_off_ac_176_15` keeps the hand-over checks and asserts the triage prompt names no explore command. `test_188_prompts.py`: delete the remaining tests except `test_the_spec_format_and_the_architect_know_notes_and_departures_ac_188_5` (kept behaviour); if a check refuses its superseded marker, retag it `# AC-299.7`.
- Do not raise `baseline.prompt_bytes` in `docs/rules/register.yml`.

**Done when:** the AC-299.3, AC-299.4 (prompt half) and AC-299.7 prompt tests pass; `cplat platform rules check` passes and the measured prompt bytes are at least 6,000 below `main`'s (428,015 when the spec was written); `git grep -n -E "/(component|system):explore|explore first|DECIDED:|--explored|cplat explore|spec discard" plugins/` finds only the two tombstones; plus `devbox run test-fast`.

## t8 — cplat explore retired, spec new --explored and spec discard gone, spec related kept

**Files:** `scripts/cplat/cplat.py`, `scripts/cplat/explore.py` (deleted), `scripts/cplat/spec_related.py` (new), `scripts/cplat/spec.py`, `scripts/cplat/spec_discard.py` (deleted), `scripts/cplat/taintrules.py`, `tests/cplat/test_188_explore_context.py` (deleted), `tests/cplat/test_188_spec_cli.py`, `tests/cplat/test_spec_related.py`
**Covers:** AC-299.5, AC-299.6, AC-299.7
**Goal:** the removed command-line parts refuse with exit 2 and do nothing; `spec related`, `spec check` of old `explored: true` specs and the notes for the architect work as before.

**Implementation notes:**
- `cplat.py`: `_removed` returns the design's `RETIRED` line for `argv[:1] == ["explore"]`; drop `"explore"` from `PLUMBING` and the usage line.
- New `spec_related.py`: `words`, `rank`, `find_specs`, `spec_text`, `_number`, `STOP`, `LIMIT` moved unchanged from `explore.py`; `spec.py`'s `related` branch imports it. Delete `explore.py`.
- `spec.py`: drop `--explored` (parser, the `--from-plan` conflict, the `new(explored=…)` parameter and its front-matter write), the `discard` subparser and branch, the `explored` field of both `list` row builders (lines 1418, 1508), the `explored must be true or false` check and the docstring sentence. Delete `spec_discard.py`.
- `taintrules.py`: drop `("explore", "context")` from `_CPLAT_PREFIXES`.
- Tests (A9): delete `test_188_explore_context.py`; `test_spec_related.py` gets its own `add_spec` helper (copied from it) and keeps its three tests unchanged. `test_188_spec_cli.py`: delete the AC-188.7 and AC-188.9 tests; keep the two AC-188.5 notes tests (retag `# AC-299.7` if a check refuses the superseded marker).

**Done when:** the AC-299.5, AC-299.6 (`spec list`, `spec check`) and AC-299.7 acceptance tests pass, `cplat spec check` passes for every spec, `cplat platform rules check` passes, `git grep -n "import explore\|spec_discard\|retro_explore"` finds nothing outside `docs/`, plus `devbox run test-fast`.
