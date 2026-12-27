# Verification — 269 Mid-build test and criterion changes are approved once

**Result:** pass
**Commit:** 95223d1f · **Base:** 62acec8b · **Trace:** 11/11 criteria named by tests · **Cycle:** 2 (since cycle 1 only `tests/cplat/test_269_land.py` changed; no code changed)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-269.1 | met | `tests/cplat/test_269_correct.py::test_a_reviewed_correction_is_recorded_and_the_build_goes_on_ac_269_1`, `::test_the_later_test_diff_passes_the_exact_content_as_pending_ac_269_1`, `::test_a_further_change_after_a_correction_is_judged_again_ac_269_1`, `::test_a_correction_does_not_escalate_the_build_ac_269_1`, `::test_the_approvals_file_holds_the_corrected_content_ac_269_1` | `scripts/cplat/testdiff_correct.py:101-131`, `scripts/cplat/corrections.py:197`, `scripts/cplat/spec.py:888`, `scripts/cplat/spec.py:2066` | The tests assert the exact output line, `pending correction (design): <reason>`, that the exact content passes, and that nothing escalates. Covered attended and unattended |
| AC-269.2 | met | `tests/cplat/test_269_correct.py::test_without_a_review_verdict_nothing_is_recorded_ac_269_2`, `::test_a_review_verdict_right_keeps_the_test_as_frozen_ac_269_2`, `::test_the_newest_verdict_counts_ac_269_2`, `::test_a_change_that_drops_a_check_is_refused_even_with_a_verdict_ac_269_2`, `::test_a_bad_kind_or_a_missing_reason_exits_2_ac_269_2`, `::test_the_review_by_the_coder_or_the_tester_is_refused_ac_269_2` | `scripts/cplat/testdiff_correct.py:50`, `scripts/cplat/testdiff_correct.py:105-127`, `scripts/cplat/spec.py:1807` | The AC-239.3 reasons come from `testdiff_defer.judge`. Exit codes and "records nothing" are asserted |
| AC-269.3 | met | `tests/cplat/test_269_task_done.py::test_an_unrecorded_change_is_reported_at_once_and_the_task_is_not_done_ac_269_3`, `::test_a_recorded_change_prints_the_pending_line_and_the_build_goes_on_ac_269_3`, `::test_a_struck_criterion_that_names_no_replaces_marker_is_a_change_ac_269_3`, `::test_follows_names_a_spec_on_main_or_a_merged_pr_ac_269_3`, `::test_a_spec_that_is_only_a_draft_on_main_is_not_followed_ac_269_3` | `scripts/cplat/corrections_gate.py:45-95`, `scripts/cplat/spec.py:1962`, `scripts/cplat/spec_corrections.py:72`, `scripts/cplat/corrections.py:76`, `scripts/cplat/spec_approved.py:87` | |
| AC-269.4 | met | `tests/cplat/test_269_task_done.py::test_a_change_to_the_specs_own_criteria_stops_the_build_with_one_question_ac_269_4`, `::test_in_a_ship_the_stop_escalates_with_cause_decision_and_records_no_correction_ac_269_4`, `::test_a_correction_cannot_be_recorded_for_the_spec_being_built_ac_269_4` | `scripts/cplat/corrections_gate.py:23-34`, `scripts/cplat/corrections_gate.py:57-64`, `scripts/cplat/spec_corrections.py:80` | Asserted: the id, the old and new text, the reason, cause `decision`, one question, the task not done, nothing recorded |
| AC-269.5 | met | `tests/cplat/test_269_correct.py::test_a_test_that_only_follows_a_renamed_path_passes_alone_ac_269_5`, `::test_the_rename_is_recorded_for_the_pr_and_needs_no_approval_ac_269_5`, `::test_another_change_beside_the_path_is_not_a_rename_ac_269_5`, `::test_a_path_that_main_did_not_rename_is_not_accepted_ac_269_5`, `::test_an_old_path_that_is_still_on_main_is_not_accepted_ac_269_5`, `::test_any_other_change_because_main_moved_is_a_correction_that_joins_the_approval_ac_269_5`; `tests/cplat/test_testdiff_rename.py` | `scripts/cplat/testdiff_rename.py:67`, `scripts/cplat/spec.py:901`, `scripts/cplat/spec.py:2133`, `scripts/cplat/corrections_pr.py:50` | |
| AC-269.6 | met | `tests/cplat/test_269_correct.py::test_the_run_record_holds_one_item_per_correction_ac_269_6`, `::test_ids_count_up_per_spec_and_a_second_correction_of_a_file_keeps_its_id_ac_269_6`, `::test_the_list_shows_text_and_json_ac_269_6`, `::test_the_pr_section_lists_each_item_with_id_file_old_new_and_reason_ac_269_6`; `tests/cplat/test_269_task_done.py::test_ship_pr_refuses_an_unrecorded_change_with_the_new_hint_ac_269_6`, `::test_ship_pr_opens_when_the_change_is_a_recorded_item_and_lists_it_ac_269_6` | `scripts/cplat/corrections.py:176-189`, `scripts/cplat/spec_corrections.py:44`, `scripts/cplat/corrections_pr.py:50`, `scripts/cplat/ship.py:940`, `scripts/cplat/pr_open.py:180`, `scripts/cplat/spec_approved.py:87` | |
| AC-269.7 | met | `tests/cplat/test_269_land.py::test_a_pending_correction_stops_the_land_before_the_merge_unattended_ac_269_7` (x3 `approve_specs`), `::test_one_question_per_item_each_with_its_key_ac_269_7`, `::test_an_attended_land_lists_the_items_and_the_commands_and_escalates_nothing_ac_269_7`; `tests/cplat/test_269_dispatch.py::test_the_waiting_stop_keeps_one_keyed_question_per_item_ac_269_7` | `scripts/cplat/ship.py:2008`, `scripts/cplat/ship.py:2027-2043`, `scripts/cplat/ship.py:600`, `scripts/cplat/appship_sched.py:120`, `scripts/cplat/needs.py:263`, `plugins/component/commands/ship.md:54` | Fixed since cycle 1. The tests now read the run store through `runlist.collect` and `needs._escalations`, the same path `cplat needs` takes (`scripts/cplat/needs.py:693-704`). They assert exactly one `escalation` need with cause `decision` and the waiting reason for 1 and for 2 items, and none for an attended land. The run store is isolated per test (`CPLAT_RUNS_DIR`, `test_269_land.py:28`). Also asserted: nothing merged, the PR open, the exact line, keys `C<n>`, suggested `approve` |
| AC-269.8 | met | `tests/cplat/test_269_settle.py::test_approving_a_test_records_its_content_as_approved_by_the_user_ac_269_8`, `::test_approving_a_criterion_change_adds_the_changed_specs_changelog_line_ac_269_8`, `::test_only_the_person_approves_ac_269_8`; `tests/cplat/test_269_dispatch.py::test_an_approve_answer_settles_the_item_and_resumes_from_land_ac_269_8`, `::test_an_answer_that_is_neither_approve_nor_reject_leaves_the_item_pending_ac_269_8`, `::test_an_unattended_session_cannot_answer_ac_269_8`; `tests/cplat/test_269_land.py::test_a_correction_settled_in_a_committed_changelog_line_no_longer_waits_ac_269_7` | `scripts/cplat/corrections_settle.py:191-215`, `scripts/cplat/corrections_settle.py:24`, `scripts/cplat/dispatch_answer.py:205-276`, `scripts/cplat/corrections.py:289` | The land test shows the merge after the item is settled |
| AC-269.9 | met | `tests/cplat/test_269_settle.py::test_rejecting_a_test_puts_the_frozen_content_back_and_reopens_the_task_ac_269_9`, `::test_a_rejection_sends_the_build_back_with_the_persons_reason_ac_269_9`, `::test_approved_items_stay_approved_when_another_is_rejected_ac_269_9`, `::test_a_second_correction_of_a_rejected_file_is_refused_and_escalates_ac_269_9`, `::test_rejecting_a_criterion_change_puts_the_approved_text_back_ac_269_9`; `tests/cplat/test_269_dispatch.py::test_a_reject_answer_reverts_and_sends_the_unit_back_to_build_ac_269_9` | `scripts/cplat/corrections_settle.py:217-274`, `scripts/cplat/buildcmd.py:198`, `scripts/cplat/testdiff_correct.py:114-119`, `plugins/component/references/build-test-approval.md` (A rebuilt task), `plugins/component/commands/build.md:60` | The tests assert that the person's reason reaches `rebuilds[]` in `build state --json`. Handing the reason to the coder is prompt text, checked by reading the two prompts (see the unresolved test-review findings below) |
| AC-269.10 | met | `tests/cplat/test_269_report.py` (all seven tests); `tests/cplat/test_runs_report.py::test_json_output_has_stable_keys_and_nothing_else_on_stdout` | `scripts/cplat/runs_report.py:189`, `scripts/cplat/runs_report.py:210`, `scripts/cplat/runs_report.py:419`, `scripts/cplat/retro_report.py:466`, `scripts/cplat/retro_report.py:577`, `scripts/cplat/retro.py:78` | Asserted: the exact line, the JSON key order, the retro week |
| AC-269.11 | met | `tests/cplat/test_269_task_done.py::test_an_unrecorded_criteria_change_is_still_refused_ac_269_11`, `::test_a_removal_that_a_replaces_marker_named_at_approval_still_passes_ac_269_11`, `::test_approve_is_still_refused_in_an_unattended_session_ac_269_11`, `::test_a_deferred_approval_neither_blocks_nor_joins_the_approval_ac_269_11`; `tests/cplat/test_269_land.py::test_pending_deferred_approvals_still_merge_and_join_no_approval_ac_269_11` | `scripts/cplat/spec_approved.py:64-91`, `scripts/cplat/ship.py:2033` | `testdiff_defer` is unchanged |

## Non-goals

- The pre-freeze test review did not change. `plugins/svc/agents/reviewer.md` is untouched, and `test_179_smoke_findings.py` only gained an `# interface:` marker comment. ✔
- Nothing is approved automatically. The land waits for the person whatever `gates.approve_specs` says (parametrized test), and an unattended session or a system coordinator is refused. ✔
- A change to the spec's own criteria stops the build and never joins the approval (AC-269.4). ✔
- The deferred approval rules of spec 239 did not change (`testdiff_defer.py` is untouched). ✔
- No web console code and no template-owned layout changes. ✔

## Deviations from the plan

- t3 named `tests/cplat/test_corrections_report.py`. The acceptance test `tests/cplat/test_269_report.py` covers it instead. Acceptable.
- t9 named the rules files `build.yml`, `build-pr.yml` and `ship.yml`, but they did not change. The new sentences in `build.md`, `build-pr.md` and `ship.md` carry their own reason clauses, and `cplat platform rules check` passed in `ci`. Acceptable.
- `docs/rules/register.yml` was rebaselined (425570 → 428035 bytes) after two benchmark runs, the fallback t9's notes allow. Acceptable.
- These files are outside every task's `files`:
  - `docs/adr/171-…` and `docs/adr/README.md`: the orchestrator creates them as design.md says.
  - `docs/specs/269-…/{spec,design,plan}.md`: pipeline files.
  - `tests/cplat/support_269.py` and `tests/cplat/test_269_*.py`: the frozen acceptance tests and their support module.
  - `tests/cplat/test_179_smoke_findings.py`: an interface marker that the rules check needs.

  All acceptable.
- In the land, `corrections_pr.waiting` wraps `corrections.sync` and `corrections.pending` (`scripts/cplat/corrections_pr.py:87`). The behaviour is the same as the contract. Acceptable.
- Every task has `done: true`. There is no `ux.md`.

## Contract

The code matches `design.md`. The one indirection is `waiting()`, listed above. ✔

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_269_land.py` | AC-269.7: no test checked that `cplat needs` shows the land's stop as one `escalation` need. The tests now check it with `runlist.collect` plus `needs._escalations`, in `escalation_needs()` | yes. The unattended tests assert exactly one need with cause `decision` and the waiting reason, for 1 and for 2 items. The attended test asserts there is no need. Every earlier assertion is kept, so the tests check more than before |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_269_settle.py` | AC-269.9 | coverage: the coder brief that carries the person's reason is prompt text and cannot be observed. Accepted: a test asserts that `rebuilds[]` carries the reason, and the prompt sentence is in `build-test-approval.md` |

## Mutation check (report only)

2 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

2 of 2 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
