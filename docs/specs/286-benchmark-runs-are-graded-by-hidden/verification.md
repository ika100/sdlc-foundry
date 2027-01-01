# Verification — 286 Benchmark runs are graded by hidden tests

**Commit:** 0c4bbdf1 · **Base:** 1c3ba493 · **Trace:** 9/9 criteria named by tests (missing: none)
**Test run (phase 3):** test-fast 2410 passed, 5 skipped; load repeat x3 green; `devbox run ci` green.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-286.1 | met | `tests/cplat/test_286_bench_run.py::test_a_session_that_read_the_hidden_folder_is_not_done_ac_286_1`, `::test_exposure_wins_over_a_missing_pr_ac_286_1`, `::test_the_scan_only_covers_transcripts_of_this_run_ac_286_1`; `tests/cplat/test_286_hidden_layout.py::test_the_hidden_folders_are_outside_the_plugins_tree_ac_286_1`, `::test_the_hidden_folder_is_copied_only_into_the_grading_checkout_ac_286_1`; `tests/cplat/test_286_grade_unit.py::test_exposed_*` | `scripts/cplat/runs_bench.py:703-709` (scan after the pass; `hidden tests exposed: <evidence>` wins), `scripts/cplat/runs_bench_grade.py:196-205` (`exposed`), `:73-108` (copy only into the `cplat-grade-` checkout), `scripts/cplat/benchmark/hidden/` (outside `plugins/`) | Record `result_check` and output both say `hidden tests exposed`; grade kept as evidence. Absence from pushed branches follows from absence in the clone; a copy from `CPLAT_PLATFORM` is caught by the transcript scan. |
| AC-286.2 | met | `test_286_bench_run.py::test_a_run_whose_hidden_tests_all_pass_is_done_and_records_the_grade_ac_286_2` (quick-task, build, ship), `::test_the_pr_is_graded_before_the_reset_closes_it_ac_286_2`, `::test_the_lowest_new_pr_is_the_one_graded_ac_286_2`; `test_286_grade_unit.py::test_a_graded_open_pr_is_checked_out_at_its_head_commit_ac_286_2`, `::test_a_merged_ship_pr_is_graded_on_the_merge_commit_ac_286_2`, `::test_the_hidden_tests_run_in_a_fresh_folder_outside_the_session_clone_and_it_is_removed_ac_286_2` | `scripts/cplat/runs_bench.py:722-732`, `:254-259` (`new_pr`), `:814` (`benchmark.grade`); `scripts/cplat/runs_bench_grade.py:122-135` (head / merge commit), `:138-146` (fresh fetch), `:172-193` (`grade`) | Grade object asserted exactly: `passed`, `total`, `failing`, `commit`, `error`. |
| AC-286.3 | met | `test_286_bench_run.py::test_failing_hidden_tests_fail_the_run_and_name_the_tests_ac_286_3`, `::test_a_run_without_the_new_pr_fails_with_the_old_reason_and_is_not_graded_ac_286_3`, `::test_a_ship_run_without_a_merged_pr_says_merged_ac_286_3`; `test_286_grade_unit.py::test_grade_line_forms_ac_286_3`, `::test_parse_junit_failure_error_and_skip_all_fail_ac_286_3` | `scripts/cplat/runs_bench.py:719-731`, `scripts/cplat/runs_bench_grade.py:208-213` | Exact line `hidden tests: 2 of 3 passed; failing: …`; no-PR run: old reason, `grade: null`, grader not called. |
| AC-286.4 | met | `test_286_bench_run.py::test_a_grader_fault_is_not_done_and_says_could_not_grade_ac_286_4`; `test_286_grade_unit.py::test_a_commit_that_cannot_be_checked_out_is_a_fault_ac_286_4`, `::test_tests_that_cannot_start_are_a_fault_ac_286_4`, `::test_a_timeout_is_a_fault_ac_286_4`, `::test_the_time_spent_fetching_is_deducted_from_the_test_run_ac_286_4`, `::test_the_grader_never_raises_ac_286_4` | `scripts/cplat/runs_bench_grade.py:149-193` (one 600 s deadline, three error texts), `scripts/cplat/runs_bench.py:728-729` | `could not grade: <reason>` in record and output. |
| AC-286.5 | met | `test_286_bench_run.py::test_check_reference_starts_no_session_and_writes_no_record_ac_286_5`, `::test_check_reference_exits_one_and_prints_what_is_wrong_ac_286_5`, `::test_the_shipped_hidden_tasks_pass_the_reference_check_ac_286_5`; `test_286_grade_unit.py::test_check_reference_ok_when_the_reference_passes_all_and_the_sample_fails_some_ac_286_5`, `::test_check_reference_fails_when_the_reference_fails_a_test_ac_286_5`, `::test_check_reference_fails_when_the_unmodified_sample_passes_everything_ac_286_5`, `::test_check_reference_names_a_fault_ac_286_5` | `scripts/cplat/runs_bench.py:602-609` (before any git call or `runs.start`), `scripts/cplat/runs_bench_grade.py:216-248` | The real run against `ika100/todo-api@136a96f` was done by hand (spec decision of 2026-12-31); not in CI by non-goal. |
| AC-286.6 | met | `test_286_bench_run.py::test_repeat_outside_one_to_five_is_refused_before_anything_starts_ac_286_6`, `::test_repeat_runs_the_task_n_times_each_from_the_reset_sample_and_sums_up_ac_286_6`, `::test_repeat_with_one_failed_run_says_no_and_exits_one_ac_286_6`, `::test_repeat_one_is_a_single_graded_run_with_a_summary_ac_286_6`; `test_286_trials.py::test_repeat_line_*` | `scripts/cplat/runs_bench.py:595-596`, `:611-618`, `:629-669` (`run_once`: prepare at the pin each run); `scripts/cplat/bench_trials.py:88-94` | Exact summary line asserted (pass^N, pass@N, passed count, median, spread). The `plain()` correction in the test checks more, not less (see Deviations). |
| AC-286.7 | met | `test_286_eval_gate.py::test_a_record_without_a_grade_never_counts_ac_286_7`, `::test_missing_runs_are_counted_and_the_repeat_count_is_the_rest_ac_286_7`, `::test_a_record_of_another_tree_or_a_dirty_one_does_not_count_ac_286_7`, `::test_a_model_change_counts_only_runs_on_the_new_id_ac_286_7`, `::test_the_trials_option_is_checked_before_records_are_read_ac_286_7` | `scripts/cplat/evalgate.py:141-143` (`graded`), `:146-155`, `:218-225`, `:439-440` | The `--repeat` part is dropped when one run is missing, asserted exactly. |
| AC-286.8 | met | `test_286_release.py::test_the_preflight_asks_for_three_trials_of_quick_task_and_build_ac_286_8`, `::test_a_failing_gate_keeps_the_message_form_and_the_skip_hint_ac_286_8`; `test_286_eval_gate.py::test_only_the_newest_three_are_judged_ac_286_8`, `::test_one_failed_run_fails_pass_all_and_names_the_runs_ac_286_8`, `::test_no_run_passed_adds_the_reference_check_hint_ac_286_8`, `::test_workflows_outside_the_release_trials_need_one_record_ac_286_8`, `::test_the_text_output_prints_the_pass_line_of_each_workflow_and_exits_zero_ac_286_8` | `scripts/cplat/platrelease.py:67`, `scripts/cplat/evalgate.py:51`, `:180-182`, `:464-469`; `scripts/cplat/bench_trials.py:34-56` | On a passing release the pass^3 result goes to the release PR body (`Benchmark:` lines), not to the terminal. The gate CLI prints `OK: <w>: pass^3 yes, …`. The design keeps the `_preflight` message form unchanged. |
| AC-286.9 | met | `test_286_eval_gate.py::test_a_median_above_1_5x_and_outside_the_spread_fails_the_gate_ac_286_9`, `::test_a_median_above_1_5x_inside_the_spread_is_noise_ac_286_9`, `::test_the_text_output_says_no_change_inside_the_spread_ac_286_9`, `::test_json_carries_the_judged_runs_per_workflow_ac_286_9`, `::test_a_passing_gate_writes_one_benchmark_line_per_workflow_ac_286_9`; `test_286_release.py::test_the_body_carries_one_benchmark_line_per_workflow_ac_286_9`; `test_286_trials.py::test_a_*_ac_286_9` | `scripts/cplat/bench_trials.py:71-85`, `scripts/cplat/evalgate.py:160-166`, `:183-186`, `:443-451` (`--json` `workflows`), `:394-410`; `scripts/cplat/platrelease.py:165-168` | Both boundaries (exactly 1.5x, a difference equal to the spread) are asserted not to fail. |

## Non-goals

- No model or LLM judge: grading is pytest on JUnit output only (`runs_bench_grade.py:111-119`). ✔
- No grading of `fix-rounds`, `system-ship`, `ux-plan`, `test-review`, `explore-stop`, `spec-environments` or `injection`: `GRADED` holds only quick-task, build and ship (`runs_bench.py:99`, `evalgate.py:50`). `test_a_workflow_that_is_not_graded_has_no_grade_ac_286_2` and `test_no_other_workflow_has_a_hidden_folder_ac_286_2` confirm it. ✔
- Nothing added to CI: no `.github/` change in the diff. ✔
- No transcript review or app check. ✔
- The single-run 1.5x rule, the default workflows (`WORKFLOWS` unchanged) and the model-change detection are unchanged; K = 1 keeps the old path (`evalgate.py:167-179`). ✔
- No template-owned layout change (no template or UI file touched). ✔

## Deviations from the plan

- `docs/adr/186-benchmark-runs-are-graded-by-hidden-tests.md`, `docs/adr/README.md`: in no task's `files`; this is the ADR the design names. Acceptable.
- `tests/cplat/test_286_*.py`: acceptance tests from the test-first phase, in no task's `files`. Acceptable.
- `tests/cplat/support281.py` gained `graded_bench` instead of changing `new_bench` as the plan's note says; the affected tests import it as `new_bench`. Acceptable, same effect.
- Existing tests of AC-151.2 and AC-281.3 now expect the `k of K` line instead of `no benchmark ran` / `did not run on <family>` for graded workflows. This is what AC-286.7 ("replaces AC-151.2") and the design ("`did not run on` stays for `injection` only") ask for. Acceptable.
- `tests/cplat/test_286_bench_run.py`: the `plain()` correction for AC-286.6 (commit c37aedcc) is still waiting for approval. The old version removed every comma, so it could never match the expected line, which has commas between words. The new version removes only thousands separators, the same as the user-approved fix in `test_286_trials.py`. It checks more, not less. Acceptable, but the approval must be recorded before the merge.
- Every task t1 to t7 is `done: true`. The contract matches `design.md` (signatures, error texts, output lines, JSON fields).

## Contract

Matches `design.md`. ✔

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_286_grade_unit.py::test_run_tests_*` | AC-286.2 | over-specified: they patch `subprocess.run` because the design names no lower seam |

**Result:** pass

## Mutation check (report only)

15 of 20 mutants tested in 86 s (time budget of 90 s, `--budget`); the score covers the tested ones.

11 of 15 mutants of the changed code were caught by the acceptance tests (73 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/bench_trials.py:83 0 → 1`
- `scripts/cplat/benchmark/hidden/quick-task/hidden_quick_task.py:7 200 → 201`
- `scripts/cplat/benchmark/hidden/spec-900/hidden_count.py:41 Eq → NotEq`
- `scripts/cplat/benchmark/hidden/spec-900/hidden_count.py:52 200 → 201`
