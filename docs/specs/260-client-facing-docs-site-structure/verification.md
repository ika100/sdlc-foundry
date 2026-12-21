# Verification — 260 Client-facing docs site structure

**Commit:** e586dfba · **Base:** ba5c1c98 · **Trace:** 15/15 criteria named by tests (`tests/cplat/test_260_docs_structure.py`)

Test run (phase 3): test-fast 860 passed, 5 skipped; load run x3 green; `devbox run ci` green.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-260.1 | met | `test_sidebar_has_the_eight_top_level_groups_in_order_ac_260_1`, `test_sidebar_why_group_holds_the_seven_pages_ac_260_1`, `test_sidebar_concepts_has_the_delivery_flow_first_ac_260_1`, `test_sidebar_guides_subgroups_and_their_pages_ac_260_1`, `test_sidebar_reference_scenarios_and_overview_pages_ac_260_1` | `site/astro.config.mjs:86` (Overview), `:104` (Why, seven labels in order), `:136` (Guides: Build/Run/Automate/Adopt/Tools), `:183` (Reference); `site/src/content/docs/concepts/delivery-flow.md:4` (label, order 1) | The tests evaluate the sidebar literal with node and compare exact label and slug lists. |
| AC-260.2 | met | `test_nav_rule_names_a_page_in_no_group_or_two_groups_ac_260_2`, `test_nav_rule_runs_in_check_docs_without_paths_ac_260_2`, `test_real_site_has_every_page_in_one_group_ac_260_2` | `scripts/docnav.py` `check_nav` (messages as contracted; landing, `reference/adr`, redirect keys exempt); `scripts/check-docs.py:258` | Fixture has an orphan page and a page in two groups; both are named, exempt pages are not. |
| AC-260.3 | met | `test_recorded_url_list_is_complete_and_sorted_ac_260_3`, `test_redirects_module_maps_the_moved_pages_ac_260_3`, `test_every_recorded_url_still_serves_or_redirects_ac_260_3`, `test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3`, `test_check_dist_accepts_a_dist_with_every_recorded_url_ac_260_3` | `site/tests/urls-before.txt` (recorded at 744caa1b, unchanged since); `site/redirects.mjs`; `site/astro.config.mjs:20`; `site/scripts/check-dist.mjs:141` | The link validator runs in the site build of CI (green). |
| AC-260.4 | met | `test_landing_hero_names_both_halves_and_has_three_actions_ac_260_4`, `test_landing_has_at_most_three_differentiators_and_one_need_line_ac_260_4`, `test_landing_prose_is_at_most_600_words_ac_260_4` | `site/src/content/docs/index.mdx:7` (tagline), `:20-29` (three actions), `:42-48` (three differentiators + compare link), `:50` (You need) | |
| AC-260.5 | met | `test_figures_rule_fails_a_hand_typed_run_figure_ac_260_5` (6 cases), `test_figures_rule_accepts_generated_figures_versions_and_code_ac_260_5`, `test_figures_rule_runs_in_check_docs_on_the_landing_page_ac_260_5`, `test_landing_and_proof_have_no_hand_typed_run_figure_ac_260_5`, `test_performance_record_has_a_cost_table_ac_260_5`, `test_measured_parser_*`, `test_measured_data_*` | `scripts/docfigures.py`; `scripts/check-docs.py:66,135`; `site/scripts/measured.mjs:73`; `site/scripts/generate-measured.mjs`; `site/src/components/Measure.astro`; `site/package.json` sync | The tests assert file and line (`index.mdx:7`, `index.mdx:5`) and exact parsed journey 51 values. |
| AC-260.6 | met | `test_proof_page_has_the_table_latest_journey_and_method_ac_260_6`, `test_proof_page_names_no_demo_repository_or_account_ac_260_6` | `site/src/content/docs/proof.mdx:11-29`; `site/src/components/JourneyTable.astro` (columns time, person, tokens, cost, defects; no repo column) | |
| AC-260.7 | met | `test_fit_page_has_the_five_sections_ac_260_7`, `test_value_page_lost_its_limits_and_links_to_fit_ac_260_7` | `site/src/content/docs/fit.md:8-47`; `site/src/content/docs/value.md` (limits removed, link to `fit/#honest-limits`) | |
| AC-260.8 | met | `test_trust_page_sections_and_never_list_ac_260_8`, `test_trust_guard_rails_each_link_to_a_page_ac_260_8` | `site/src/content/docs/trust.md:8-29` | Defect to fix: `trust.md:12` is missing a line break, so two approval bullets render as one item with a literal "- **A merge…**". The content the criterion asks for is there, so the verdict stays `met`. |
| AC-260.9 | met | `test_delivery_flow_page_has_one_diagram_and_decisions_ac_260_9`, `test_delivery_flow_svg_follows_the_diagram_rules_ac_260_9`, `test_merging_guide_links_to_the_flow_instead_of_repeating_ac_260_9` | `site/src/content/docs/concepts/delivery-flow.md:11,28`; `docs/img/diagrams/delivery-flow.svg`; `docs/auto-merge.md:16` (In short replaced by a link; setup sections kept) | |
| AC-260.10 | met | `test_plain_text_removes_spec_numbers_ac_260_10` (4 cases), `test_generated_configuration_page_has_a_heading_per_key_ac_260_10`, `test_generated_cplat_page_has_a_heading_per_command_ac_260_10`, `test_reference_pages_are_in_plain_language_scope_ac_260_10`, `test_check_docs_plain_scope_lists_reference_and_new_pages_ac_260_10` | `site/scripts/lib.mjs:193` (`plainText`); `site/scripts/generate-reference.mjs:104` (key headings), `:126` (one section per command); `scripts/check-docs.py:62` (`PLAIN`), `:220` (`--generated`); `.github/workflows/ci.yml` step after the build | |
| AC-260.11 | met | `test_reference_pages_come_from_their_docs_files_ac_260_11`, `test_concept_pages_link_to_the_reference_pages_ac_260_11`, `test_run_records_page_holds_the_split_sections_ac_260_11` | `site/scripts/sync-docs.mjs` (`reference/domain-model`, `reference/run-records`); `site/src/content/docs/concepts/shapes.md` (table region removed, link added); `docs/run-records.md` | |
| AC-260.12 | met | `test_unattended_delivery_is_a_setup_guide_ac_260_12`, `test_adopting_is_split_in_three_pages_ac_260_12`, `test_length_rule_counts_prose_words_ac_260_12`, `test_length_rule_ignores_code_and_tables_ac_260_12`, `test_check_docs_reports_a_long_page_with_its_count_ac_260_12`, `test_no_reader_page_is_over_the_limit_ac_260_12` | `scripts/docprose.py:24,346`; `docs/unattended-delivery.md`, `docs/run-gates.md`, `docs/live-usage.md`, `docs/run-records.md`, `docs/ADOPTING.md`, `docs/migrating-from-4x.md`, `docs/troubleshooting.md`; `docs/STYLE-GUIDE.md` | |
| AC-260.13 | met | `test_duplicate_pages_are_removed_and_redirected_ac_260_13`, `test_autonomy_comparison_lives_in_compare_ac_260_13`, `test_concept_pages_link_to_the_reference_pages_ac_260_11` | `site/src/content/docs/scenarios/ship-a-product.md` and `docs/autonomy-levels.md` deleted; `site/redirects.mjs`; `site/src/content/docs/compare.md` (`## Autonomy compared`); `docs/USER-JOURNEY.md` (What you get, Check it merged in) | `test_changelog_entry_for_the_docs_structure_ac_260_13` only checks that the changelog fragment exists. The other tests cover this criterion. |
| AC-260.14 | met | `test_watch_a_real_run_is_byte_identical_ac_260_14` | `site/src/content/docs/get-started/watch-a-run.mdx` is not in the diff; the sha256 is pinned | |
| AC-260.15 | met | `test_identity_count_finds_home_paths_and_the_owner_ac_260_15`, `test_identity_check_fails_a_page_above_its_baseline_ac_260_15`, `test_identity_rule_runs_in_check_docs_ac_260_15`, `test_real_reader_pages_stay_within_the_identity_baseline_ac_260_15`, `test_new_pages_pass_every_style_rule_ac_260_15`, `test_new_pages_name_commands_as_code_ac_260_15`, `test_changed_pages_add_no_command_outside_code_ac_260_15` | `scripts/docidentity.py`; `scripts/docs-identity-baseline.json` (recorded at 744caa1b; later change only removes the deleted page, whose count was 0); `scripts/check-docs.py:259` | |

## Non-goals

- No phase-A content was redone, and no new framework, search service or client-side renderer was added. No npm package was added and the lock file did not change (`site/package.json` changes only its `sync` script). ✔
- `watch-a-run.mdx`, recordings and screenshots are unchanged. ✔
- No ADR, spec or full performance record was rewritten. `docs/PERFORMANCE.md` gains the cost table and loses the homepage instruction, as the design decided. `docs/CHANGELOG.md` changes one link target, from the deleted `autonomy-levels.md` to the compare page, and no wording. This is acceptable: a dead link fix, not a rewrite. ✔
- Template-owned layout: the Overview group absorbs the former Community group as AC-260.1 asks. No header or footer change. ✔
- No release. ✔

## Deviations from the plan

- `docs/RESOURCES.md` (new, published at `reference/domain-model/resources` through an autogenerated Reference entry) is in no task's `files`. Acceptable: the person decided this split on 2026-12-21 (stop of spec-260.1).
- These pinned tests changed outside the task lists: `test_resources_115_cmds`, `test_bucket_116_cmds`, `test_cache_118_cmds`, `test_broker_119_cmds`, `test_scale_120_cmds`, `test_upgrade_121_ops`, `test_201_delivery`, `test_227_delivery` and `test_228_docs`. Acceptable: each change only moves the read to the split page (`RESOURCES.md` or `several-clusters.md`), with the same needles and assertions, as the person's answer allows.
- `tests/cplat/test_248_docs.py` now skips the generated `reference/adr` and `reference/changelog.md` site pages. Acceptable: the test's docstring and `HISTORY` already exempt their sources (`docs/adr`, `docs/CHANGELOG.md`). The generated copies are git-ignored history.
- `docs/specs/225-…/record/blocks.md` drops the two rows of the deleted `ship-a-product.md`. Acceptable: the page no longer exists.
- `docs/several-clusters.md` is published at `guides/clusters/several-clusters`, not the planned `guides/several-clusters`, and is listed by an autogenerate entry under Run. `docs/dispatch-policy.md` was not created, which the plan allows. Both are acceptable: each page is in exactly one group (nav rule green).
- `trust.md` has a fourth section, "Who stands behind it", beyond the three in the contract. Acceptable: it is additive, and the contract's links are present.
- Cosmetic, not blocking: in `site/astro.config.mjs` two autogenerate entries share a line with their neighbours (`},              ],` and `} },            { label: 'Run records…'`). See also the `trust.md:12` line-break defect under AC-260.8.
- Every task has `done: true`. The design's departure from assumption A5 (one PR) is recorded in the design.

## Contract

Matches `design.md`: sidebar groups and slugs, the redirect map (three entries), the `check-dist` message, the `measured.json` shape and formats, the `figures`/`nav`/`identity`/length rule messages, the `--generated` mode, and the `PLAIN` additions. ✔

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_260_docs_structure.py` | answer | Harness fix: `with_prelude` on the two `uv` stubs, and the dist fixture deletes `guides/user-journey/index.html` before `check_dist` (approved by the person on 2026-12-21) | No. No assert line changed (diff 0e8307c8..HEAD). Removing the recorded URL makes the missing-URL test reach the behaviour it asserts, and the added `assert gone.is_file()` makes it stricter. |

**Result:** pass

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
