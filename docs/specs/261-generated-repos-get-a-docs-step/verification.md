# Verification — 261 Generated repos get a docs step

**Result:** pass
**Commit:** 91a66506 · **Base:** c295ad0 (acceptance tests; spec-261 diff read against main's merged commit 3c61f458) · **Trace:** 14/14 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-261.1 | met | `tests/cplat/test_261_docs_decision.py::test_docs_needed_in_the_spec_decides_over_the_criteria`, `::test_docs_none_in_the_spec_decides_over_the_criteria`, `::test_an_unknown_docs_value_fails_the_check_naming_the_allowed_values`, `::test_the_json_has_exactly_the_contract_keys`; `test_261_registry_prompts.py::test_the_product_manager_sets_the_docs_field_and_the_spec_format_lists_it` | `scripts/cplat/spec_docs.py:31`, `:91-93`; `scripts/cplat/spec.py:345` | exact reason `docs: <value> is set in spec.md`, exit 1 with `docs must be one of needed, none (got maybe)` |
| AC-261.2 | met | `test_261_docs_decision.py::test_a_criterion_a_consumer_sees_needs_docs_and_names_the_word` (endpoint, flag, env var, config key, visible), `::test_nothing_a_consumer_sees_needs_no_docs`, `::test_a_withdrawn_criterion_does_not_count` | `scripts/cplat/spec_docs.py:22-28`, `:43-66` | reason names the matched word and the criterion id |
| AC-261.3 | met | `test_261_docs_decision.py::test_a_field_that_disagrees_passes_the_check_with_a_warning`, `::test_a_needed_field_the_detector_does_not_confirm_warns_too`, `::test_a_field_that_agrees_or_is_absent_prints_no_docs_warning` | `scripts/cplat/spec_docs.py:69-78`; `scripts/cplat/spec.py:1880-1883` | exit 0, one `WARNING:` line with field, answer and matched words |
| AC-261.4 | met | `test_261_docs_decision.py::test_a_shape_without_the_step_answers_none_whatever_the_spec_says` (library-python, library-typescript, no shape), `::test_a_shape_with_the_step_follows_the_detector`, `::test_the_platform_repo_itself_has_no_docs_step` | `scripts/cplat/spec_docs.py:84-87` | |
| AC-261.5 | met | `test_261_registry_prompts.py::test_only_the_service_shapes_and_the_website_declare_the_docs_writer`, `::test_a_flag_without_the_agent_fails_the_registry_check`, `::test_a_library_or_non_deployable_shape_cannot_declare_it`, `::test_a_flagged_shape_routes_its_plugins_docs_writer`, `::test_every_other_shape_has_no_docs_writer_key` | `shapes.yml:12` (+5 entries); `scripts/shapes.py:180-187`; `scripts/cplat/shapecmd.py:52-53` | |
| AC-261.6 | met | `test_261_build_docs.py::test_start_refuses_when_the_answer_is_none_and_changes_nothing`, `::test_start_opens_the_build_docs_phase_between_verify_and_image`, `::test_the_brief_holds_criteria_matches_contract_and_diff_summary`, `::test_a_spec_without_a_contract_gets_none`, `::test_a_website_brief_is_for_users_and_has_no_export`; `test_261_registry_prompts.py::test_the_build_command_points_to_the_docs_reference_between_verification_and_the_pr`, `::test_the_reference_asks_cplat_first_and_runs_the_agent_only_for_needed`, `::test_the_agent_is_a_small_sonnet_writer_that_runs_nothing` | `scripts/cplat/builddocs.py:142-183`; `plugins/component/commands/build.md:108`; `plugins/component/references/build-docs.md:5-10` | one repair retry on `FAIL` follows the design's Build step contract; ship gets it through build Phases 0–6 (no ship.md change needed) |
| AC-261.7 | met | `test_261_build_docs.py::test_blocks_and_api_md_pass_and_are_committed`, `::test_text_outside_the_blocks_fails_naming_the_file`, `::test_any_other_file_fails_naming_it`, `::test_a_new_block_goes_at_the_end_of_the_readme`, `::test_a_new_block_in_the_middle_is_refused`, `::test_an_unbalanced_marker_is_refused`, `::test_an_unknown_block_is_refused`, `::test_a_missing_readme_may_be_created_holding_only_blocks`, `::test_restore_puts_every_changed_path_back_and_keeps_the_commits`; `test_261_registry_prompts.py::test_the_agent_names_the_blocks_and_the_api_file_by_audience` | `scripts/cplat/builddocs.py:99-114`, `:193-234`, `:239-252`; `plugins/*/agents/docs-writer.md` | |
| AC-261.8 | met | `test_261_build_docs.py::test_start_exports_the_document_and_commits_only_that_file`, `::test_the_state_file_records_the_base_and_the_export_hash`, `::test_a_repo_without_the_recipe_exports_nothing`, `::test_a_failing_export_stops_the_step_with_its_last_line`, `::test_the_agent_may_not_write_the_export`, `::test_api_md_must_link_to_the_export`; `test_261_system_readme.py::test_service_python_ships_the_export_recipe_and_documents_it` | `scripts/cplat/builddocs.py:148-158`, `:206-215`; `templates/service-python/devbox.json:24` | the link rule applies when `docs/api.md` exists (design Contract) |
| AC-261.9 | met | `test_261_build_docs.py::test_the_check_lists_the_criteria_the_blocks_cover`, `::test_a_matched_criterion_the_blocks_do_not_name_is_missing_not_a_failure`, `::test_only_active_criteria_count_as_covered`; `test_261_registry_prompts.py::test_the_reviewer_has_a_docs_mode_and_the_verification_format_a_docs_section` | `scripts/cplat/builddocs.py:216-220`; `plugins/svc/agents/reviewer.md:39`; `plugins/svc/skills/spec-format/references/verification.md:37-47` | prompt side tested for structure (spec 168) |
| AC-261.10 | met | `test_261_system_readme.py::test_a_component_add_writes_the_block_into_a_new_readme`, `::test_the_text_outside_the_block_is_unchanged_by_add_set_and_remove`, `::test_a_set_that_exposes_a_component_lists_its_url_without_a_port`, `::test_a_remove_drops_the_component_from_the_block`, `::test_a_promote_adds_the_environment_to_the_components_row`, `::test_the_block_is_rewritten_not_duplicated_and_stable`, `::test_write_creates_a_missing_readme_and_appends_a_missing_block`, `::test_discarding_a_failed_command_restores_the_readme`, `::test_a_pull_request_commits_the_readme_with_the_generated_folders` | `scripts/cplat/system_readme.py:17-50`; `scripts/cplat/gitops.py:83-84`, `:182`, `:210`; `scripts/cplat/model.py:474` | no agent, no port |
| AC-261.11 | met | `test_261_registry_prompts.py::test_every_new_prompt_has_a_register_file`, `::test_the_rules_check_passes_and_the_prompts_fit_the_baseline`, `::test_the_agent_has_register_entries_and_passes_the_rules_check`, `::test_the_change_has_a_changelog_fragment` | `docs/rules/plugins/**/docs-writer.yml`, `docs/rules/plugins/component/references/build-docs.yml`, `docs/rules/plugins/svc/agents/{reviewer,product-manager}.yml`, `docs/rules/plugins/component/commands/build.yml` | merged prompts 421552 B fit main's baseline 425570 B; `docs/rules/register.yml` is unchanged against main, so no raise happened and none bypassed `rebaseline` (user decision 2026-12-26/27) |
| AC-261.12 | met | `test_261_measure.py::test_the_benchmark_record_shows_the_steps_tokens_time_and_share`, `::test_a_run_without_the_step_records_that_it_did_not_run`; `test_261_docs_marker.py::test_the_image_phase_waits_for_a_docs_step` | `scripts/cplat/runs_bench.py:536-556`, `:730-731`, `:748-750`; `scripts/cplat/mutation.py:362-394` | build benchmark: `docs_step.ran` true, **704186 tokens (16.8% of the run)** and **49.0 s** (commit eff950ee) |
| AC-261.13 | met | `test_261_measure.py::test_the_kill_threshold_is_five_percent`, `::test_the_record_states_tokens_share_time_and_verdict`, `::test_a_share_over_the_threshold_without_correct_docs_removes_the_step_and_opens_one_issue`, `::test_a_share_over_the_threshold_with_correct_docs_keeps_the_step`, `::test_a_share_over_the_threshold_nobody_judged_is_unjudged_and_opens_no_issue`, `::test_an_open_issue_with_the_same_title_is_not_filed_twice`, `::test_the_journey_record_gets_the_step_as_a_follow_up`, `::test_the_text_output_has_a_docs_step_line` | `scripts/cplat/journey_measure.py:253-297`, `:399`, `:423-425` | mechanism verified; the post-release journey measurement itself is still to come |
| AC-261.14 | met | `test_261_docs_decision.py::test_the_settings_opt_out_beats_the_spec_field`, `::test_docs_opt_out_reads_only_none`, `::test_any_other_docs_setting_is_an_error`; `test_261_build_docs.py::test_a_repo_that_opted_out_gets_no_step_and_an_untouched_readme`, `::test_a_shape_without_the_step_gets_none_even_when_the_spec_asks`; `test_261_system_readme.py::test_the_readme_stays_project_owned_in_every_template`, `::test_a_new_service_or_website_readme_starts_with_the_two_empty_blocks` | `scripts/cplat/settings.py:236-247`; `scripts/cplat/spec_docs.py:88-89`; `templates/*/README*` | `_skip_if_exists` unchanged |

## Non-goals

No `copier.yml` or `_skip_if_exists` change, `/component:fix` untouched, no library shape flagged, no docs site, help screens or translations. No template-owned layout change; only project-owned READMEs got empty blocks. ✔

## Deviations from the plan

- `scripts/cplat/mutation.py` (in no task's `files`): `--write` skips the `build:image` marker when the docs step follows, so the `build:docs` phase is recorded; acceptable, approved in the stop answer of 2026-12-26 and tested by `test_261_docs_marker.py`.
- `tests/cplat/test_261_docs_marker.py` added after the red commit: an extra acceptance test (AC-261.12); acceptable.
- `tests/cplat/test_124_command.py`, `test_247_migrate.py`, `test_backup_new_bucket_860.py`, `test_settings_commands_187.py` now allow `README.md` in gitops PRs: the direct consequence of AC-261.10; acceptable. `test_152_mutation.py` gained an `# interface:` mark for the rules check; acceptable. Cosmetic: `after =sysdoc(world)` in `test_124_command.py:100`.
- t8 raised no baseline (`docs/rules/register.yml` net unchanged against main): the merged prompts fit main's baseline; acceptable, user decision 2026-12-26/27.
- `scripts/cplat/journey_measure.py:22-23` imports `core` twice; harmless, a nit.

All tasks t0–t8 are `done: true`.

## Contract

Matches `design.md` (spec docs JSON and reasons, settings error, registry errors, `--start/--check/--restore` texts and JSON, system README block, benchmark and journey `docs_step`). The design's departures (step in `build.md`, `templates/system/README.md.jinja` instead of `gitops-app`) are recorded there. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_261_build_docs.py` | type-only: the fake `devbox` script is wrapped with `waiting.with_prelude`; no assertion changed | yes |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_261_measure.py` | assertions kept | the store fixture attaches a store, so the follow-up is flushed there; the test now reads store files plus the buffer and still asserts exactly one `docs_step` follow-up with `remove` | no |
| `tests/cplat/test_261_registry_prompts.py` | answer | line 125 key `cplat component build` (promptrefs keys are two words) plus the literal `cplat component build docs <id> --start`; the baseline test now asserts prompts within the baseline, approved 2026-12-21 and 2026-12-27 | no: the AC asks only that any raise go through `rebaseline`, and no raise happened |

## Mutation check (report only)

8 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

7 of 8 mutants of the changed code were caught by the acceptance tests (88 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/buildcmd.py:257 and → or`
