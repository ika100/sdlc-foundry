# Verification — 260 Client-facing docs site structure

**Result:** pass
**Commit:** ab1664ee · **Base:** 9524cb8f · **Trace:** 15/15 criteria named by tests (`tests/cplat/test_260_docs_structure.py`, plus `test_docnav_unit.py`, `test_225_doc_look.py`, `test_docfigures_unit.py`, `test_docprose_length_unit.py`)

Test run (phase 3, after the land re-plan): `cplat quiet test-fast` on the five traced files, 170 passed; `cplat quiet quality` ok. The full suite was not run locally, because full local runs hang on this machine for an unrelated reason (the person's answer to stop spec-260.5). CI runs the full suite on the PR.

This review covers the re-plan after the land conflict with `main` (spec 266; conflicts in `docs/unattended-delivery.md` and `site/astro.config.mjs`). The merge `42758887` took `main`'s sidebar, and `3b5e8c47` applied the eight groups again on top of it. The `unattended-delivery.md` split survived the merge, and `main`'s new land-conflict bullet (ADR-166) now sits in `docs/run-gates.md:143`, the page that holds its section.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-260.1 | met | `test_sidebar_has_the_eight_top_level_groups_in_order_ac_260_1`, `test_sidebar_why_group_holds_the_seven_pages_ac_260_1`, `test_sidebar_concepts_has_the_delivery_flow_first_ac_260_1`, `test_sidebar_guides_subgroups_and_their_pages_ac_260_1`, `test_sidebar_reference_scenarios_and_overview_pages_ac_260_1` | `site/astro.config.mjs:86` (Overview), `:105-114` (Why, seven labels in order), `:117` (Concepts), `:137-182` (Build/Run/Automate/Adopt/Tools), `:185` (Reference), `:199` (For maintainers); `site/src/content/docs/concepts/delivery-flow.md` front matter (label, order 1) | The tests evaluate the sidebar with node and compare the exact label and slug lists. |
| AC-260.2 | met | `test_nav_rule_names_a_page_in_no_group_or_two_groups_ac_260_2`, `test_nav_rule_runs_in_check_docs_without_paths_ac_260_2`, `test_real_site_has_every_page_in_one_group_ac_260_2`, `test_docnav_unit.py` | `scripts/docnav.py:112` (`check_nav`); `scripts/check-docs.py:258` | The fixture has an orphan page and a page in two groups, and both are named. The landing page, `reference/adr` and redirect keys are not named. |
| AC-260.3 | met | `test_recorded_url_list_is_complete_and_sorted_ac_260_3`, `test_redirects_module_maps_the_moved_pages_ac_260_3`, `test_every_recorded_url_still_serves_or_redirects_ac_260_3`, `test_check_dist_fails_a_recorded_url_that_is_missing_ac_260_3`, `test_check_dist_accepts_a_dist_with_every_recorded_url_ac_260_3` | `site/redirects.mjs:3-7`; `site/astro.config.mjs:7-11,20`; `site/scripts/check-dist.mjs:136-143`; `site/tests/urls-before.txt` | `3b5e8c47` recorded the URL list again. It only adds lines (the new pages, plus `main`'s json-outputs page and ADR 164 to 168) and removes none, so every pre-change URL is still checked. The link validator runs in the CI site build. |
| AC-260.4 | met | `test_landing_hero_names_both_halves_and_has_three_actions_ac_260_4`, `test_landing_has_at_most_three_differentiators_and_one_need_line_ac_260_4`, `test_landing_prose_is_at_most_600_words_ac_260_4`, `test_225_doc_look.py` landing test | `site/src/content/docs/index.mdx:7` (tagline), `:20-29` (three actions), `:42-48` (three differentiators and the compare link), `:50` (You need); `scripts/docprose.py:24,346` | |
| AC-260.5 | met | `test_figures_rule_fails_a_hand_typed_run_figure_ac_260_5` (6 cases), `test_figures_rule_accepts_generated_figures_versions_and_code_ac_260_5`, `test_figures_rule_runs_in_check_docs_on_the_landing_page_ac_260_5`, `test_landing_and_proof_have_no_hand_typed_run_figure_ac_260_5`, `test_performance_record_has_a_cost_table_ac_260_5`, `test_measured_parser_*`, `test_measured_data_*`, `test_docfigures_unit.py` | `scripts/docfigures.py:20`; `scripts/check-docs.py:66,135`; `site/scripts/measured.mjs`; `site/scripts/generate-measured.mjs`; `site/src/components/Measure.astro`; `index.mdx:40,46` (`<Measure/>` only) | The tests assert the file and line (`index.mdx:7`, `index.mdx:5`) and the exact parsed values of journey 51. |
| AC-260.6 | met | `test_proof_page_has_the_table_latest_journey_and_method_ac_260_6`, `test_proof_page_names_no_demo_repository_or_account_ac_260_6` | `site/src/content/docs/proof.mdx:11-29`; `site/src/components/JourneyTable.astro` | The Method section has four sentences and links to `reference/performance`. |
| AC-260.7 | met | `test_fit_page_has_the_five_sections_ac_260_7`, `test_value_page_lost_its_limits_and_links_to_fit_ac_260_7` | `site/src/content/docs/fit.md:8,16,23,33,43`; `site/src/content/docs/value.md:52` | |
| AC-260.8 | met | `test_trust_page_sections_and_never_list_ac_260_8`, `test_trust_guard_rails_each_link_to_a_page_ac_260_8` | `site/src/content/docs/trust.md:8-30` | The line-break defect the earlier verification found at `trust.md:12` is fixed: the four approval bullets are now separate list items. |
| AC-260.9 | met | `test_delivery_flow_page_has_one_diagram_and_decisions_ac_260_9`, `test_delivery_flow_svg_follows_the_diagram_rules_ac_260_9`, `test_merging_guide_links_to_the_flow_instead_of_repeating_ac_260_9` | `site/src/content/docs/concepts/delivery-flow.md:28`; `docs/img/diagrams/delivery-flow.svg`; `docs/auto-merge.md:16` | `main`'s change to `auto-merge.md` did not bring back `## In short`. |
| AC-260.10 | met | `test_plain_text_removes_spec_numbers_ac_260_10` (4 cases), `test_generated_configuration_page_has_a_heading_per_key_ac_260_10`, `test_generated_cplat_page_has_a_heading_per_command_ac_260_10`, `test_reference_pages_are_in_plain_language_scope_ac_260_10`, `test_check_docs_plain_scope_lists_reference_and_new_pages_ac_260_10` | `site/scripts/lib.mjs:193` (`plainText`, capitalised `Spec NNN` included since `7992cee7`); `site/scripts/generate-reference.mjs`; `scripts/check-docs.py:62,220`; `.github/workflows/ci.yml` (`--generated`) | |
| AC-260.11 | met | `test_reference_pages_come_from_their_docs_files_ac_260_11`, `test_concept_pages_link_to_the_reference_pages_ac_260_11`, `test_run_records_page_holds_the_split_sections_ac_260_11` | `site/scripts/sync-docs.mjs` (`reference/domain-model`, `reference/run-records`); `site/src/content/docs/concepts/shapes.md`; `docs/run-records.md` | |
| AC-260.12 | met | `test_unattended_delivery_is_a_setup_guide_ac_260_12`, `test_adopting_is_split_in_three_pages_ac_260_12`, `test_length_rule_counts_prose_words_ac_260_12`, `test_length_rule_ignores_code_and_tables_ac_260_12`, `test_check_docs_reports_a_long_page_with_its_count_ac_260_12`, `test_no_reader_page_is_over_the_limit_ac_260_12`, `test_docprose_length_unit.py` | `scripts/docprose.py:24,340-346`; `docs/unattended-delivery.md` (setup sections only), `docs/run-records.md`, `docs/run-gates.md`, `docs/live-usage.md`, `docs/ADOPTING.md`, `docs/migrating-from-4x.md`, `docs/troubleshooting.md` | The split held after the merge with `main`; `main`'s 255 subsection stays in the setup guide, and its 266 bullet moved to `run-gates.md`. |
| AC-260.13 | met | `test_duplicate_pages_are_removed_and_redirected_ac_260_13`, `test_autonomy_comparison_lives_in_compare_ac_260_13` | `scenarios/ship-a-product.md` and `docs/autonomy-levels.md` deleted; `site/redirects.mjs:3-7`; `site/src/content/docs/compare.md` (`## Autonomy compared`) | `test_changelog_entry_for_the_docs_structure_ac_260_13` only checks that the fragment exists. The other two tests cover the criterion. |
| AC-260.14 | met | `test_watch_a_real_run_is_byte_identical_ac_260_14` | `get-started/watch-a-run.mdx` is not in the diff and its sha256 is pinned; only its place in the sidebar changes (`astro.config.mjs:116`) | |
| AC-260.15 | met | `test_identity_count_finds_home_paths_and_the_owner_ac_260_15`, `test_identity_check_fails_a_page_above_its_baseline_ac_260_15`, `test_identity_rule_runs_in_check_docs_ac_260_15`, `test_real_reader_pages_stay_within_the_identity_baseline_ac_260_15`, `test_new_pages_pass_every_style_rule_ac_260_15`, `test_new_pages_name_commands_as_code_ac_260_15`, `test_changed_pages_add_no_command_outside_code_ac_260_15`, `test_docnav_unit.py` (identity counting) | `scripts/docidentity.py:19,34`; `scripts/docs-identity-baseline.json`; `scripts/check-docs.py:259` | |

## Non-goals

- Phase A was not redone. No new framework, search service or client-side renderer was added, and no npm package. `site/package.json` changes only its `sync` script. ✔
- `watch-a-run.mdx`, recordings and screenshots are unchanged. ✔
- No ADR, spec or full performance record was rewritten. `docs/PERFORMANCE.md` gains the cost table, as the design decided. ✔
- Template-owned layout: the former Community group is folded into Overview, as AC-260.1 asks. No header or footer change. ✔
- No release. ✔

## Deviations from the plan

- The re-plan marked t5 to t10 done without new commits. Acceptable: their work was already on the branch and survived the merge, and `3b5e8c47` (t1) applied the sidebar again. The traced tests pass on HEAD.
- `site/tests/urls-before.txt` was recorded again from a later tree, not from the last build before the change. Acceptable: the change only adds lines and removes none, so the list still covers every pre-change URL (`/guides/autonomy-levels/`, `/guides/domain-model/` and `/scenarios/ship-a-system/` included). The added lines are new URLs that the site must now keep serving too.
- "Public JSON outputs" (`reference/json-outputs`, added on `main` by spec 263 after this design) moved from Reference to For maintainers (`astro.config.mjs:208`), because the design's Reference list does not include it and the AC-260.1 test pins that list. Acceptable for this spec: the page still serves and is in exactly one group. The spec 263 owner may want it back under Reference for readers.
- Carried over from the earlier verification, still acceptable:
  - `docs/RESOURCES.md` is a split the person decided at stop spec-260.1.
  - The pinned tests repointed to the split pages keep the same assertions.
  - `docs/several-clusters.md` is published at `guides/clusters/several-clusters`.
  - `trust.md` has a fourth section, "Who stands behind it".
  - `test_248_docs.py` skips the generated history pages.
- Every task has `done: true`. The design records its departure from A5 (one PR instead of two).

## Contract

Matches `design.md` in:

- the sidebar groups and slugs;
- the three-entry redirect map;
- the `check-dist` message;
- the `measured.json` shape;
- the messages of the `figures`, `nav`, `identity` and page-length rules;
- `--generated`;
- the `PLAIN` additions.

The one exception is the json-outputs placement above. ✔

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_260_docs_structure.py` | harness fix | `with_prelude` on the two `uv` stubs; the dist fixture deletes `guides/user-journey/index.html` before `check_dist` (approved by the person on 2026-12-21) | No. In `git diff 0e8307c8 HEAD`, no assert line changed or was removed. Removing the recorded URL makes the missing-URL test reach the behaviour it asserts. The added `assert gone.is_file()` makes the test stricter. |

## Mutation check (report only)

Skipped: no changed source line to mutate.
