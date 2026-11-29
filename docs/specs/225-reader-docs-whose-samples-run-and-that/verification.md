# Verification — 225 Reader docs whose samples run and that read well (PR 1 of 3)

**Result:** pass
**Commit:** a77d6097 (re-verified after the fix round bdb2c9ab..a77d6097; first pass on a8e16d91 failed AC-225.5 and AC-225.6) · **Base:** 740adee4 · **Trace:** 6/12 criteria named by tests (AC-225.7 to AC-225.12 belong to PR 2 and PR 3)

Scope of this PR: AC-225.1 to AC-225.6 (samples, consistency with the code). The real-run record is [record/README.md](record/README.md) (blocks in [record/blocks.md](record/blocks.md)).
Phase 3: `devbox run ci` green; cluster e2e core `E2E OK`, `doc blocks: 0 run, 0 failed`. Fix round: local `devbox run ci` green again; the e2e was not rerun (no marker changed). Suppressions: none. Tightened tests: one (below). Unresolved test-review findings: none.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-225.1 | met | `tests/cplat/test_225_doc_samples.py::test_an_unmarked_block_fails_with_file_and_line_ac_225_1`, `::test_manual_without_a_reason_fails_ac_225_1`, `::test_an_illustration_must_still_parse_or_hold_a_placeholder_ac_225_1`, `::test_a_system_manifest_illustration_is_validated_ac_225_1`, `::test_the_site_shows_the_reason_of_a_manual_block_ac_225_1`, `::test_every_block_on_the_real_reader_pages_is_marked_ac_225_1` | `scripts/docsamples.py:68` (marker parse), `scripts/docsamples.py:148` (`check_samples`: unmarked, reason, YAML parse, placeholder, manifest), `scripts/docsamples.py:52` (reader pages), `site/src/plugins/remark-sample-notes.mjs:21` (note "Not run automatically: <reason>"), `site/astro.config.mjs` | Tests assert file:line messages for each failure kind and the visible note. The site plugin is wired through `@astrojs/markdown-satteri`, which is only a transitive dependency of `astro` in `site/package-lock.json`, not a direct one in `site/package.json`; works with npm hoisting, but fragile. |
| AC-225.2 | met | `tests/cplat/test_225_doc_samples.py::test_a_block_that_exits_non_zero_fails_with_page_and_line_ac_225_2`, `::test_shown_output_is_compared_after_normalising_ac_225_2`, `::test_each_block_runs_in_a_fresh_scratch_area_ac_225_2`, `::test_blocks_run_without_network_ac_225_2`, `::test_a_repo_block_runs_in_a_generated_repository_ac_225_2`, `::test_the_fast_suite_has_one_case_per_reader_page_with_fast_blocks_ac_225_2`; `tests/cplat/test_doc_samples_pages.py::test_fast_blocks_pass` | `scripts/docsamples_run.py:61` (normalise ids, times, hashes, paths), `:127` (generated repo per shape), `:167` (no-network env, `gh` shim), `:211` (`run_block`), `:272` (`run_page`) | Real pages: 3 `fast` blocks, all YAML file blocks (ADOPTING.md:41, concepts/domain-model.md:38, scenarios/ship-a-product.md:14); none uses `repo=`, so on the real pages nothing runs a command yet. |
| AC-225.3 | met | `tests/cplat/test_225_doc_samples.py::test_e2e_blocks_run_in_page_order_and_are_counted_ac_225_3`, `::test_e2e_blocks_use_the_e2e_system_port_and_folder_ac_225_3`, `::test_a_failing_e2e_block_fails_with_page_and_line_ac_225_3`, `::test_the_cluster_e2e_runs_the_doc_blocks_and_fails_on_one_ac_225_3` | `tests/e2e/run.sh:2150-2157` (step "Doc blocks of the reader pages", `fail "doc block …"`), `scripts/docsamples_run.py:199` (system/port substitution) | No reader block is marked `e2e`, so the real e2e ran 0 blocks. Acceptable for the wording; the quickstart curl blocks target a Python `/health` the Java `e2e-api` does not serve (`tests/e2e/run.sh:419`), so they are not drop-in e2e blocks. |
| AC-225.4 | met | `tests/cplat/test_225_doc_samples.py::test_the_record_names_version_date_and_links_ac_225_4`, `::test_the_record_lists_every_marked_block_with_a_result_ac_225_4` | `record/README.md` (5.30.0, 2026-11-28, re-pinned to commit `e82436c7`), `record/blocks.md` (30 rows: 17 passed, 13 manual) | The test compares the record against the blocks at the run commit (both directions) and the result format. Manual reasons are real: `cluster-up` reads `gh auth token` unless both tokens are set (`templates/gitops-app/scripts/local-cluster.sh:334`); the rest need GitHub repos, Claude Code sessions or a real cluster, which the non-goals place under `manual`. The reason no block is `e2e` (record/README.md) holds: the quickstart curls hit `/health` and `/tasks` of a Python service, the e2e's `e2e-api` is Java (`tests/e2e/run.sh:419` probes `/actuator/health/readiness`) and plain `curl` exits 0 on a 404, so such a run would pass without proving the sample. The count mistakes of the first pass are fixed (`pages-get-started.md`: 2 manual; `pages-concepts.md`: line 38). |
| AC-225.5 | met | `tests/cplat/test_225_doc_samples.py::test_every_reader_page_is_judged_in_a_pages_record_ac_225_5` | `record/pages-*.md`; source `scripts/cplat/newapp.py:139` | Fixed since the first pass: `scenarios/ship-a-product.md:27,29,37,50` now name `shop-gitops` and `--system acme/shop-gitops`; `scenarios/own-clusters.md:26-27` `/cluster:add acme/shop-gitops`, `acme/todo-gitops`; `docs/ADOPTING.md` `my-saas-gitops`. Each is recorded `fixed:`. No other `--system <owner>/<repo>` or `/cluster:add` without `-gitops` is left on the reader pages. 15 more statements match the source (table below). The test checks the record's form only; statement truth rests on this review, which the criterion allows (it asks for the comparison and the record). |
| AC-225.6 | met | `tests/cplat/test_225_doc_samples.py::test_an_unknown_cplat_subcommand_fails_in_blocks_and_spans_ac_225_6`, `::test_a_flag_the_parser_does_not_accept_fails_ac_225_6`, `::test_an_unknown_shape_fails_with_the_registry_ids_ac_225_6`, `::test_a_plugin_agent_that_does_not_exist_fails_ac_225_6`, `::test_a_stale_generated_list_fails_ac_225_6`, `::test_write_generated_renders_the_starter_set_and_shapes_ac_225_6`, `::test_a_hand_written_starter_set_outside_a_generated_region_fails_ac_225_6`, `::test_a_hand_written_shape_list_outside_a_generated_region_fails_ac_225_6`, `::test_the_real_pages_hold_no_hand_written_starter_set_or_shape_list_ac_225_6` | `scripts/docrefs.py:117` (cplat verbs), `:51` (parser flags), `:137` (shapes), `:149` (agents), `:189` (stale regions), `:185` (inline shape ids), `:231` (`_hand_written`: a line or bullet run with all four starter plugins, or 8+ shape ids, outside a region fails), `:268` | Regions now on `README.md:50`, `docs/ARCHITECTURE.md:17,25`, `docs/ADOPTING.md:120`, `concepts/shapes.md:8,10`, `docs/templates.md`, `docs/USER-JOURNEY.md`, `docs/QUICKSTART.md:28`, `get-started/local-cluster.md:15`. The rule is a heuristic (all four starter names on one line; at least 8 shape ids): a partial list of fewer than 8 ids is not caught, which is fine, since the criterion is about the shape list and the starter set. Side effect: `docs/DOMAIN-MODEL.md` (cache paragraph) changed "shared by every component" to "used by every component" only to avoid a false positive; the meaning holds. |
| AC-225.7 | pending (PR 2) | | | |
| AC-225.8 | pending (PR 2) | | | |
| AC-225.9 | pending (PR 3) | | | |
| AC-225.10 | pending (PR 3) | | | |
| AC-225.11 | pending (PR 3) | | | |
| AC-225.12 | pending (PR 3) | | | |

## AC-225.5 spot check (statements against the source)

| Page statement | Source | Verdict |
|---|---|---|
| Budget 180 min, 60 invocations, 6 reruns, $15 (concepts, scenarios, other) | `scripts/cplat/budget.py:43` | right |
| Five autonomy levels, prod capped at `act` (compare.md names four, noted in record) | `scripts/cplat/autonomy.py:22-23` | right |
| Postgres 16 to 18 upgrade targets, 15 deprecated (concepts/addons.md) | `templates/gitops-app/scripts/render.py:236,283-284` | right |
| Staging pins `sha-<40>` (concepts/environments.md, HOW-IT-WORKS) | `scripts/cplat/promote.py:98,121` | right |
| Starter set `shared`, `system`, `component`, `platform` | `plugins/starter/.claude-plugin/plugin.json` | right |
| Port 8088 or the next free one, `LOCAL_HTTP_PORT` | `templates/gitops-app/scripts/local-cluster.sh:12,84` | right |
| Alert poll every 15 minutes | `templates/gitops-app/.github/workflows/alerts.yml:7` | right |
| Headless `acceptEdits` | `scripts/cplat/headless.py:264` | right |
| Dispatcher rules start with `label:p0` | `scripts/cplat/dispatch_policy.py:47` | right |
| Host `taskboard-api.taskboard-dev.localhost` | `templates/gitops-app/scripts/render.py:39` | right |
| `GITOPS_TOKEN` is the one manual step (QUICKSTART) | `scripts/cplat/newsvc.py:215-227` | right |
| `/component:set --expose` merges its own PR unless told not to | `plugins/component/commands/set.md:19` | right |
| `/component:new --system <org>/<gitops-repo>` (ADOPTING.md:32) | `scripts/cplat/newsvc.py:63-65` | right |
| Build phase 3 is one CI gate (USER-JOURNEY) | `plugins/component/commands/build.md:87` | right |
| `cluster-up` uses your `gh` login unless `REPO_TOKEN`/`PULL_TOKEN` | `local-cluster.sh:334-338` | right |
| GitOps repo of `/system:new` is `shop-gitops` (ship-a-product.md:27) | `scripts/cplat/newapp.py:139` (`f"{system}-gitops"`) | right (fixed in bdb2c9ab..a77d6097; was `shop`) |
| `/cluster:add acme/shop-gitops` (own-clusters.md:26) | `newapp.py:139`, `plugins/cluster/commands/add.md` | right (fixed; was `acme/shop`) |
| `bump_template_pins.py` renders the Java, TypeScript, .NET and Go shapes and `web-nextjs` (templates.md, reworded) | same set as the former hand list (no `library-go` exists in `shapes.yml`) | right |

## Non-goals

No ADR, spec or plugin README content was reworked as a reader page; `docs/AGENTS.md` is excluded from the checks (`test_the_reader_pages_exclude_internal_documents_ac_225_1`). No console feature or screenshot. No template-owned layout change: `site/astro.config.mjs` only adds the Markdown processor with the sample-note plugin, `site/src/styles/custom.css` only adds `.sample-manual`. No release. ✔

## Deviations from the plan

- `docs/adr/135-doc-sample-markers.md`, `136-reader-page-readability-bar.md`, `137-themed-diagrams-inlined-at-build.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: the decisions come from `design.md`, and the repo asks for an ADR per lasting decision. 136 and 137 cover PR 2 and PR 3 decisions early.
- `spec.md` (status `building`) and `tests/cplat/test_225_doc_samples.py` (the frozen acceptance tests) are in no task's `files`. Acceptable: workflow files.
- Tasks t1–t5, c1–c6, e1 and r1 are `done: true`. Tasks of PR 2 and PR 3 are open by design.

## Contract

No API contract; the marker syntax (`<!-- sample: … -->`, `{/* sample: … */}`), runner output (`==> doc block`, `FAIL <page>:<line>: <reason>`, `doc blocks: N run, M failed`) and region names (`shapes`, `starter`) match `design.md`. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_225_doc_samples.py` (commit be2d295f) | AC-225.6: the tests checked only existing generated regions; a hand-written starter set or shape list outside a region did not fail (the first review's TEST LOOSER) | yes: fixture pages with a hand-written starter set (sentence, plain words, bullet list) and the full shape list (sentence, bullets) must fail with file and line naming the generated region; the real reader pages must hold none. The fixtures use the registry's ids, so they follow `shapes.yml`. |

## Fix round (bdb2c9ab..a77d6097)

The first pass failed AC-225.5 (GitOps repo named `shop` on ship-a-product and own-clusters) and AC-225.6 (hand-written lists on README, ARCHITECTURE, ADOPTING; test looser). Both are fixed and the record is re-pinned to `e82436c7`; the record counts are corrected.
