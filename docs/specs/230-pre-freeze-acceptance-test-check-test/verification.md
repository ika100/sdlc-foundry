# Verification — 230 Pre-freeze acceptance-test check; test-diff approves added tests

**Result:** fail
**Commit:** 87ec7128 · **Base:** b670bd3e · **Trace:** 6/6 criteria named by tests (missing: none) · **Cycle:** 3

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-230.1 | met | `tests/cplat/test_230_test_review.py::test_the_five_kinds_are_defined_once_in_this_order_ac_230_1`, `::test_the_reviewer_names_every_kind_in_order_and_the_reply_format_ac_230_1`, `::test_the_reviewer_reads_the_whole_design_and_the_other_tests_ac_230_1`, `::test_build_phase_1_passes_the_whole_design_to_the_reviewer_ac_230_1`, `::test_build_phase_1_maps_findings_to_the_flag_and_skips_the_tester_on_none_ac_230_1` | `scripts/cplat/testreview.py:19` (`KINDS`), `plugins/svc/agents/reviewer.md:33-35`, `plugins/component/commands/build.md:41-42` | These tests cover the wiring: the whole design is passed in, the five kinds and the reply format are defined, and no tester round runs when there are no findings. Whether the agent really finds the contradictions is tested by AC-230.2. |
| AC-230.2 | met | `tests/cplat/test_230_seed_eval.py` (17 test functions, lines 47-204: seed shape, `parse`/`score`/`judge`, `runs_bench.result`) | `scripts/cplat/benchmark/seeds/test-review.json`, `scripts/cplat/testreview_eval.py:47`, `scripts/cplat/runs_bench.py:111` (`prepare_fixture`), `:229-235`, `scripts/cplat/evalgate.py:32,60` | The harness and scorer are covered by the seed tests. The real reviewer ran in benchmark run `20261208T181422Z-204bd38b` (2026-12-08, `cplat platform runs benchmark test-review --plugins plugins` on this worktree at ae4ae289, outcome `done`, no failed result check). It reported all five seeded problems, one per kind: fixture (AC-903.2), contract (AC-903.1), design (AC-903.2), test pair (AC-903.4), criterion (AC-903.1). Two earlier runs failed before the review: the seed had no permissions (fixed in 065d47df), then it declared `shape:` in `.platform-settings.yml`, which cplat refuses in a component repo (fixed in ae4ae289, frozen-test line approved by the user). |
| AC-230.3 | met | `tests/cplat/test_230_test_review.py::test_findings_line_counts_kinds_in_kind_order_ac_230_3`, `::test_the_command_records_each_kind_found_ac_230_3`, `::test_the_command_lists_kinds_in_kind_order_and_keeps_unresolved_lines_ac_230_3`, `::test_an_unknown_kind_exits_1_naming_the_kinds_and_commits_nothing_ac_230_3`, `::test_an_unknown_kind_is_refused_before_the_already_reviewed_check_ac_230_3`, `::test_findings_without_kinds_is_still_accepted_ac_230_3` | `scripts/cplat/testreview.py:108-117` (`findings_line`), `:129`, `:146-149` (checked before any git call) | The tests assert the exact body line, exit 1 with an error that names the allowed kinds, that no commit is made, and that `--findings <n>` alone still works. |
| AC-230.4 | met | `tests/cplat/test_230_added_tests.py::test_added_functions_and_helpers_pass_ac_230_4`, `::test_a_method_added_to_an_existing_test_class_passes_ac_230_4`, `::test_added_tests_with_ac_205_changes_name_both_ac_230_4`, `::test_the_test_names_are_in_source_order_ac_230_4`, `::test_the_check_prints_the_line_and_records_nothing_ac_230_4`, `::test_nothing_is_recorded_with_tighten_or_approve_ac_230_4` | `scripts/cplat/testdiff_added.py:86-147`, `scripts/cplat/spec.py:826,848` | The tests assert the exact output line, exit 0 and an empty approvals file. |
| AC-230.5 | met | `tests/cplat/test_230_added_tests.py::test_a_change_that_is_more_than_added_tests_is_refused_ac_230_5`, `::test_a_changed_constant_is_refused_ac_230_5`, `::test_a_name_used_as_a_fixture_string_is_refused_ac_230_5`, `::test_a_refused_file_keeps_its_old_reason_ac_230_5`, `::test_a_changed_test_beside_an_added_one_is_refused_by_the_command_ac_230_5` | `scripts/cplat/testdiff_added.py:104-147` (`None` on every refusal), `scripts/cplat/spec.py:848-849` | The tests assert that the first reason equals `spec.formatting_only(old, new, FILE)`, the reason this path gave before spec 230 (tightened in dc383298). |
| AC-230.6 | met | `tests/cplat/test_230_added_tests.py::test_the_fallback_selection_accepts_the_new_file_ac_230_6`, `::test_the_cli_prints_the_added_test_file_line_and_exits_0_ac_230_6`, `::test_a_deleted_frozen_file_is_still_refused_in_the_fallback_ac_230_6`, `::test_a_new_file_without_a_test_or_with_an_autouse_is_refused_in_the_fallback_ac_230_6`, `::test_an_explicit_new_file_keeps_todays_refusal_ac_230_6` | `scripts/cplat/testdiff_added.py:150-165`, `scripts/cplat/spec.py:833` (fallback only) | The tests assert the exact `added test file:` line and exit 0, and that a deleted file still gets `new or deleted file`. The user approved the matching changes to test_172 and test_spec on 2026-12-07. |

## Non-goals

- Unresolved findings still do not block the freeze, and there is still one tester round with no second review (`build.md:41`). ✔
- No path lets a coder change a frozen test. A change to an existing test is still refused. ✔
- Other languages keep the refusal: `judge` and `judge_new` return `None` for files that are not `.py`. ✔
- No mechanical contradiction detector was added: `testreview_eval` only scores a reviewer reply. ✔
- No template layout was changed. ✔

## Deviations from the plan

- The user's decision of 2026-12-08 (spec.md:62-63) is carried out: the seed has permission rules, the benchmark ran (run `20261208T181422Z-204bd38b`), and the run id is recorded under AC-230.2.
- `spec.main` gains a branch so that `--approve`/`--tighten` record nothing for files that only add tests. The design does not describe it, but AC-230.4 requires it, and the file is in t3's files. Acceptable.
- The `docs/rules/...` register files listed in t2 did not change. No new rule entry was needed, and the rules check is green. Acceptable.
- The design says the ADRs are created in "t6", but the plan creates them in t5. ADRs 145 and 146 exist. Acceptable (a typo).
- The test files and spec files are in no task's `files`. They belong to the tester and the spec. Acceptable.

## Contract

Contracts 1 to 3 match the code. Contract 4 matches the letter of the design: the seed enables `svc` and `component`. The user's decision adds a requirement on top of it: the seed needs permission rules before the benchmark can work. One small gap remains: the reviewer prompt words the `design` kind more narrowly than Contract 1, which also names data rules. The prompt does tell the reviewer to read the whole design.
