# Verification — 291 Benchmark runs compare plain, light and full setups

**Result:** pass
**Commit:** 8165115e · **Base:** dd2e7d30 · **Trace:** 13/13 criteria named by tests

Test paths: `C` = `tests/cplat/test_291_compare_command_acceptance.py`, `M` = `tests/cplat/test_291_compare_modules_acceptance.py`, `U` = `tests/cplat/test_runs_compare_unit.py`, `S` = `tests/cplat/test_compare_session_unit.py`.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-291.1 | met | `C::test_the_dry_run_prints_the_27_runs_in_rounds_and_starts_nothing`, `C::test_the_dry_run_prints_the_full_prompt_of_every_cell`, `C::test_the_same_command_continues_with_the_runs_that_have_no_valid_record`, `C::test_a_run_record_carries_the_design_fields`, `U::test_the_comparison_runs_the_27_in_rounds_and_ends_with_the_report_line`, `U::test_a_second_start_runs_only_what_has_no_valid_record` | `scripts/cplat/runs_compare.py:111` (schedule in rounds), `:376` (one run: prepare/reset, grade, record), `:537` (loop) | The order, the resume (invalid and outdated runs are run again), the record fields and the prompt of every cell are all asserted. |
| AC-291.2 | met | `C::test_max_cost_above_the_limit_is_refused`, `C::test_a_model_without_its_own_price_entry_is_refused_and_no_older_price_is_used`, `C::test_uncommitted_changes_in_plugins_are_refused`, `C::test_an_unconfigured_run_store_is_refused`, `C::test_a_public_run_store_is_refused`, `C::test_a_sample_repo_that_is_not_private_is_refused`, `C::test_a_failing_reference_check_stops_a_trial_and_a_comparison`, `C::test_check_reference_prints_a_line_per_candidate_and_starts_no_session`, `C::test_a_comparison_starts_no_run_once_the_spending_limit_is_reached`, `C::test_a_trial_starts_no_run_once_the_spending_limit_is_reached`, `U::test_the_projected_cost_is_printed_once_after_round_one`, `M::test_an_older_models_price_is_not_taken_for_a_newer_id` | `scripts/cplat/runs_compare.py:478-512` (refusals), `:258` (reference on original and adopted), `:456` (limit lines), `:472` (projection); `scripts/cplat/usage_cost.py:39` | The spent sum covers trial, invalid and outdated runs (USD 120.00 fixture). The exact limit lines are asserted. |
| AC-291.3 | met | `M::test_the_three_setups_get_the_same_statement_and_instruction_word_for_word`, `M::test_plain_and_light_prompts_have_no_slash_command_agent_or_foundry_term`, `M::test_the_spec_of_full_adds_only_front_matter_and_criterion_ids`, `M::test_a_statement_with_a_foundry_term_is_refused_naming_the_word`, `M::test_only_the_first_line_of_a_prompt_names_specs` | `scripts/cplat/compare_tasks.py:51` (statement check), `:119-143` (common, prompts, spec_text); `scripts/cplat/budget.py` | A test-review finding about the tasks-file seam is resolved: `TASKS` exists at `compare_tasks.py:21` and `load` reads it when called (`:74`). |
| AC-291.4 | met | `C::test_a_plain_session_has_none_of_the_foundry_and_nothing_personal`, `C::test_a_light_session_has_the_claude_md_without_agents_and_a_plugin_with_only_the_launcher_and_hooks`, `M::test_headless_passes_the_setting_sources_to_claude`, `M::test_anything_personal_breaks_every_setup`, `M::test_plain_breaks_with_a_plugin_an_agent_a_command_or_an_instruction_file`, `M::test_light_breaks_when_its_claude_md_names_a_command_or_an_agent`, `M::test_full_breaks_with_a_plugin_from_outside_the_checkout` | `scripts/cplat/compare_session.py:217` (plan per setup), `:383` (cplat off PATH), `scripts/cplat/compare_loaded.py` (`breaks`), `scripts/cplat/headless.py` | |
| AC-291.5 | met | `C::test_a_main_model_that_is_not_the_asked_one_makes_the_run_invalid`, `C::test_an_unreadable_loaded_list_makes_the_run_invalid`, `C::test_a_loaded_list_that_breaks_the_setup_makes_the_run_invalid`, `C::test_a_read_of_another_runs_pr_makes_the_run_invalid`, `C::test_a_grading_fault_makes_the_run_invalid`, `C::test_an_invalid_run_is_run_again_by_the_next_start`, `M::test_another_runs_pr_is_a_forbidden_read`, `M::test_the_public_todo_api_repo_is_a_forbidden_read`, `M::test_another_remote_branch_is_a_forbidden_read` | `scripts/cplat/runs_compare.py:364`, `:396-431`; `scripts/cplat/compare_loaded.py:380` (usage limit, network); GitHub faults through `RuntimeError` at `runs_compare.py:397` | |
| AC-291.6 | met | `C::test_every_setup_runs_with_the_same_permission_rules_in_a_clone_without_claude_files`, `M::test_the_limits_and_the_private_samples_are_the_same_for_every_task`, `M::test_permission_rules_have_a_stable_hash_and_a_changed_statement_a_new_one`, `S::test_the_adoption_commit_has_a_fixed_identity_and_dates`, `S::test_start_rev_refuses_a_root_commit_with_another_tree` | `scripts/cplat/runs_compare.py:348` (record head), `scripts/cplat/compare_session.py:36-37`, `:135`; adoption note at `scripts/cplat/compare_report.py:128` | |
| AC-291.7 | met | `C::test_a_run_that_ends_without_a_new_pr_needs_a_person`, `C::test_a_pr_whose_hidden_tests_fail_needs_no_person_and_counts_as_not_passed`, `C::test_a_passing_run_needs_no_person`, `S::test_person_needed_checks_escalated_then_limit_then_no_pr`, `S::test_a_full_step_that_escalates_or_ends_on_its_budget_stops_the_run`, `S::test_the_time_limit_ends_a_session`, `S::test_the_cost_limit_ends_a_session` | `scripts/cplat/compare_session.py:573`; `scripts/cplat/runs_compare.py:432` | The command test covers `no PR` only. `escalated` and `limit` are asserted in the session unit tests (see the test-review table). |
| AC-291.8 | met | `C::test_the_report_header_and_figures_per_setup_and_task`, `C::test_the_json_report_has_the_figures_without_the_trial_runs`, `C::test_the_report_counts_invalid_runs_apart_and_the_runs_that_needed_a_person`, `C::test_an_explicit_comparison_id_is_reported_and_the_default_is_the_newest`, `C::test_the_report_text_shows_median_and_spread_of_cost_tokens_and_minutes` | `scripts/cplat/compare_report.py:115-230`; `scripts/cplat/runs_compare.py:644` | |
| AC-291.9 | met | `C::test_a_gap_of_five_runs_is_clearly_better_and_full_gets_the_verdict`, `C::test_a_gap_of_four_is_no_clear_difference`, `C::test_the_verdict_is_the_first_line_that_applies`, `C::test_when_every_run_passed_the_report_says_the_tasks_are_too_easy`, `C::test_an_incomplete_comparison_prints_the_figures_and_no_decision`, `C::test_a_metric_differs_only_when_strictly_above_the_larger_spread`, `C::test_the_direction_of_a_clear_gap_and_the_verdict_when_plain_is_best` | `scripts/cplat/compare_report.py` (`aggregate`, `render`) | The exact verdict lines and the boundary (a gap of 5 against 4, a gap above the spread against one equal to it) are asserted. |
| AC-291.10 | met | `M::test_parse_drops_comparison_records_their_followups_and_every_descendant`, `M::test_the_release_gate_reads_none_of_them`, `M::test_the_runs_report_counts_none_of_them_and_names_no_comparison_model` | `scripts/cplat/runs_report.py:37-88`; `retro.py` and `rules_rebaseline.py` read the store through `parse` | |
| AC-291.11 | met | `C::test_a_trial_runs_plain_three_times_and_writes_one_record_each`, `C::test_a_finished_trial_run_is_not_started_again`, `C::test_a_trial_run_carries_the_id_of_the_open_comparison`, `U::test_a_fourth_candidate_cannot_be_tried_once_three_tasks_are_qualified` | `scripts/cplat/runs_compare.py:509-510`, `:569` | The refusal of a 4th task is asserted in the unit test with an injected 4th candidate (see the test-review table). |
| AC-291.12 | met | `C::test_a_task_that_does_not_qualify_gives_its_reason[*]`, `C::test_a_trial_run_without_a_pr_qualifies_nothing`, `C::test_a_change_since_the_trial_outdates_it[*]`, `C::test_confirm_needs_an_interactive_terminal`, `C::test_confirm_shows_the_statement_and_the_failed_tests_and_stores_the_answer[*]`, `C::test_confirm_of_a_task_without_a_failed_pr_is_refused` | `scripts/cplat/runs_compare.py:464`, `:599`; `scripts/cplat/compare_records.py` (`qualification`) | Every reason line is asserted. |
| AC-291.13 | met | `C::test_a_folder_with_a_refused_word_stops_the_command_before_the_first_session`, `C::test_the_dry_run_prints_the_names_and_exits_1_on_a_hit`, `C::test_a_neutral_dry_run_shows_the_names_and_no_benchmark_variable`, `C::test_a_description_with_a_refused_word_is_a_hit_of_the_command`, `C::test_foundry_variables_and_the_spec_commit_are_not_hits`, `M::test_names_with_a_refused_word_between_non_letters_are_hits`, `M::test_words_inside_longer_words_are_not_hits`, `M::test_case_and_plural_s_do_not_hide_a_word`, `M::test_a_variable_name_of_the_benchmark_is_a_hit_a_foundry_variable_is_not_listed_as_added`, `M::test_a_statement_may_say_full_but_not_bench_or_benchmark`, `tests/cplat/test_compare_neutral_unit.py::test_env_hits_check_values_and_foreign_names_only` | `scripts/cplat/runs_compare.py:296-310`, `:520`; `scripts/cplat/compare_neutral.py` | The command checks commit authors (`runs_compare.py:302`) and variable names and values (`:303`). The word check for them is asserted at function level (see the test-review table). The command adds no branch names or PR texts of its own, because the session creates them. |

## Non-goals

- There is no CI or release wiring: no workflow changed, and ADR-193 keeps the records out of every gate. ✔
- There is no LLM judge: grading uses hidden tests only (`compare_grade.py`). ✔
- No agent was removed or changed, and nothing under `plugins/` changed. ✔
- Nothing is published: records stay in the private store and the terminal (`runs_compare.py:211`, `runs_report.py` parse). ✔
- No template-owned layout changed. ✔

## Deviations from the plan

- `docs/adr/193-comparison-runs-stay-out-of-gates.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: the plan names ADR-193.
- `tests/cplat/test_291_*_acceptance.py` are in no task's `files`. Acceptable: these are the frozen acceptance tests.
- `tests/cplat/test_runs.py` is in no task's `files`. Its `stored`/`followups` fixture helpers now tell follow-ups apart by content, because follow-ups now have keyed signatures (`runs.py:79`, t13). Acceptable: no assertion changed.
- `spec.md` is in no task's `files`. It only records the user's answer to the stop of t9. Acceptable.
- The `build` candidate points at `scripts/cplat/benchmark/hidden/spec-900` from spec 286, which has not merged. Its reference check fails until 286 merges. Acceptable: the spec ties `build` to 286's hidden tests, and the plan (human_steps, t4) says so.
- Every task has `done: true`. The contract matches `design.md`: the command options, the output lines and the record fields are all asserted above.

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `M::test_a_statement_with_a_foundry_term_is_refused_naming_the_word` | AC-291.3 | contract: no named way to inject a tasks file. Resolved: `compare_tasks.TASKS` (`compare_tasks.py:21`) is read when `load` is called, so the monkeypatch works and the slash-command refusal names "component". |
| `C` (command tests) | AC-291.11 | criterion: three tasks are already qualified, with no fourth candidate or seam. Covered by `U::test_a_fourth_candidate_cannot_be_tried_once_three_tasks_are_qualified`, which injects a 4th candidate through `compare_tasks.load`. |
| `C` (command tests) | AC-291.7 | criterion: `escalated` and `limit` need a full headless session or a limit end. Covered by `S::test_person_needed_checks_escalated_then_limit_then_no_pr`, `S::test_a_full_step_that_escalates_or_ends_on_its_budget_stops_the_run` and the time and cost limit tests. The command passes the result straight through (`runs_compare.py:432`). |
| `C` (command tests) | AC-291.13 | criterion: the sample repo name, commit author, variable names and values cannot be injected through the command. The word check on them is asserted by `M::test_names_with_a_refused_word_between_non_letters_are_hits` and `test_compare_neutral_unit.py::test_env_hits_check_values_and_foreign_names_only`. The command applies it to each kind (`runs_compare.py:299-303`). |

## Mutation check (report only)

10 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

3 of 10 mutants of the changed code were caught by the acceptance tests (30 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/compare_grade.py:127 return value → None`
- `scripts/cplat/compare_grade.py:145 200 → 201`
- `scripts/cplat/compare_loaded.py:295 and → or`
- `scripts/cplat/compare_loaded.py:119 Eq → NotEq`
- `scripts/cplat/compare_records.py:49 and → or`
- `scripts/cplat/compare_records.py:79 or → and`
- `scripts/cplat/compare_records.py:172 0 → 1`
