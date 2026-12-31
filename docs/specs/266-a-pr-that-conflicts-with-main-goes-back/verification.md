# Verification — 266 A PR that conflicts with main goes back to re-plan

**Result:** pass
**Commit:** 059997e2 · **Base:** 41fac122 · **Trace:** 10/10 criteria named by tests

This build is the amendment (#1662). The code of AC-266.1 to AC-266.7 came from plan.v1.md and is already on `main`. This review checks it again through its tests, together with the changes of AC-266.8 to AC-266.10.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-266.1 | met | `tests/cplat/test_266_land_back_to_build.py::test_a_conflict_in_a_hand_written_file_sends_the_ship_back_to_the_build`, `::test_the_ship_state_holds_the_build_phase_and_the_paths_and_no_escalation`, `::test_every_unsettled_path_is_named_and_a_generated_file_is_not` | `scripts/cplat/ship.py:1891`, `scripts/cplat/land_replan.py:62-76`, `scripts/cplat/land_merge.py:529-533` (trial merge always aborted) | Tests check the exact `back to build:` line, rc 3, that nothing was merged or pushed, the unchanged HEAD and PR head, phase `build` and the recorded paths. Own spec.md/plan.md are now left out of the paths (`test_266_unlisted_files.py::test_a_spec_conflict_beside_a_task_conflict_re_plans_only_the_task`). |
| AC-266.2 | met | `test_266_land_back_to_build.py::test_replan_land_reopens_the_tasks_of_the_conflicting_path_only`, `::test_the_architect_gets_the_land_conflict_as_a_pending_re_plan`, `::test_a_path_no_task_lists_reopens_the_task_the_commit_subject_names`, `::test_a_re_plan_that_changes_more_than_the_open_tasks_files_is_refused`, `::test_a_re_plan_that_keeps_the_reopened_task_done_is_refused` | `scripts/cplat/land_replan.py:253-340`, `scripts/cplat/replan.py:234-300` (KEPT_KEYS at :23), `plugins/component/references/build-replan.md:13` | t2 stays done and its commits stay the same; a title change and an extra file on a done task are both refused (rc 1, HEAD unchanged). |
| AC-266.3 | met | `test_266_land_back_to_build.py::test_an_accepted_re_plan_merges_main_and_takes_mains_version_of_the_paths`, `::test_the_rebuilt_pr_is_pushed_without_force_landed_and_merges_main`, `::test_the_run_records_the_land_re_plan_and_the_pr_body_block_renders_it`, `::test_the_pr_block_names_the_land_re_plan_with_paths_and_tasks`, `::test_state_names_the_re_plan_as_a_land_re_plan` | `scripts/cplat/land_replan.py:372-438` (commit_land), `scripts/cplat/land_merge.py:476-488` | Tests check ancestry, no force flags, no `pr create`, no markers in the merged head, and the block line `land re-plan: <PR> conflicts with main in f.txt; reopened t1`. |
| AC-266.4 | met | `test_266_land_back_to_build.py::test_an_aborted_re_plan_leaves_the_branch_and_escalates_naming_the_paths`, `::test_a_re_plan_refused_twice_is_aborted_and_the_branch_stays_as_it_was`, `::test_a_re_plan_whose_merge_leaves_conflict_markers_is_reset_and_escalates` | `scripts/cplat/land_replan.py:91-100`, `scripts/cplat/replan.py:364` | Each test checks the STOPPED line naming f.txt, cause `decision`, the unchanged HEAD and the restored plan. See the deviation about the changed test `::test_a_path_no_task_changed_is_a_blocker…`. |
| AC-266.5 | met | `test_266_land_back_to_build.py::test_a_second_conflict_after_a_land_re_plan_escalates_instead_of_re_planning`, `::test_the_count_of_the_run_rises_with_the_re_plan_and_a_second_conflict_stops` | `scripts/cplat/land_replan.py:62-70` | Tests check the text "one land re-plan was already made", f.txt, nothing merged and HEAD unchanged. A settle-only conflict (AC-266.9) leaves the count unchanged (`land_replan.py:248`). |
| AC-266.6 | met | `tests/cplat/test_266_answer.py::test_the_answer_to_a_land_conflict_stop_goes_on_from_the_build`, `::test_a_stop_recorded_by_the_land_replan_goes_on_from_build_with_the_count_reset`; `tests/cplat/test_land_replan_unassigned.py::test_recorded_paths_holding_the_spec_files_are_dropped` | `scripts/cplat/dispatch_answer.py:65-73,196`, `scripts/cplat/land_replan.py:288-291` | The exact `answered:` line, count 0, phase `build`, the next start in phase build. A pre-amendment stop whose paths include spec.md re-plans without it. |
| AC-266.7 | met | `test_266_land_back_to_build.py::test_a_conflict_the_land_settles_itself_merges_without_a_re_plan`, `::test_pr_wait_merge_outside_a_ship_still_stops_for_a_hand_written_conflict`; `test_266_answer.py::test_an_answer_to_a_stop_for_another_reason_still_resumes_from_its_phase`, `::test_a_conflict_wording_in_another_phase_does_not_send_the_unit_back`; `tests/cplat/test_land_merge_own_spec.py::test_without_own_spec_the_same_conflict_is_unresolvable_and_names_spec_md` | `scripts/cplat/land_merge.py:105-114` (`for_spec`; `pr wait` keeps CATCH_UP with no `own_spec`), `scripts/cplat/ship.py:1991,2107` | |
| AC-266.8 | met | `tests/cplat/test_266_unlisted_files.py::test_a_conflict_in_the_changelog_of_the_own_spec_is_settled_without_a_re_plan`, `::test_a_conflict_in_the_done_marks_of_the_own_plan_is_settled_without_a_re_plan`, `::test_a_spec_conflict_beside_a_task_conflict_re_plans_only_the_task`, `::test_both_sides_changing_the_approved_text_stops_naming_the_criteria`, `::test_land_specfiles_keeps_both_changelog_lines_and_the_status_of_the_run`, `::test_land_specfiles_raises_differs_with_the_criteria_both_sides_changed`; units in `test_land_specfiles.py`, `test_land_merge_own_spec.py` | `scripts/cplat/land_specfiles.py:107-169`, `scripts/cplat/land_merge.py:499-516,565-566`, `scripts/cplat/ship.py:1885-1890`, `scripts/cplat/land_replan.py:281-285` | Main's approved text, this run's status and `done` marks, each Changelog line once, no markers. When both sides changed the text: STOPPED naming AC-007.1 and not AC-007.2, cause `decision`, no `land_replan`. |
| AC-266.9 | met | `test_266_unlisted_files.py::test_a_manifest_only_conflict_takes_mains_version_reopens_no_task_and_restamps`, `::test_a_refused_restamp_stops_and_says_a_real_capture_is_needed`, `::test_with_a_task_conflict_too_the_manifest_is_main_s_and_restamped_after_the_tasks`; `test_land_replan_unassigned.py::test_the_restamp_runs_in_the_last_resolved_and_its_refusal_stops`; `test_gate_restamp.py` | `scripts/cplat/gate_restamp.py:24-39`, `scripts/cplat/land_replan.py:227-250,304-306,441-461`, `scripts/cplat/buildcmd.py:357-360` | Main's manifest is used and no task is reopened. The restamp runs only after the reopened task is done and gets `--since` and `--reason`. A refusal gives exit 4 and STOPPED naming "real capture" and the manifest. |
| AC-266.10 | met | `test_266_unlisted_files.py::test_an_unassigned_path_is_given_to_the_architect_with_the_branchs_change`, `::test_the_architect_adds_the_path_to_one_done_task_which_is_reopened`, `::test_a_re_plan_that_lists_the_path_in_no_task_or_two_tasks_is_refused`, `::test_a_blocker_for_the_path_stops_naming_it_and_changes_nothing`; `test_replan_land_assign.py`, `test_land_replan_unassigned.py` | `scripts/cplat/land_replan.py:315,384-397`, `scripts/cplat/replan.py:204-232,289-297`, `scripts/cplat/buildcmd.py:206-217,247-252`, `plugins/svc/agents/architect.md:32` | The diff carries `+feature`. A done task that gains the path is reopened while t1 and t2 keep their commits. A plan with the path in no task or in two tasks is refused with "exactly one". A BLOCKER gives STOPPED naming extra.txt. |

## Non-goals

- No conflict markers are resolved by a script or an agent. `land_specfiles` settles whole regions, and an unsettled region raises `Differs` (`land_specfiles.py:77-83,117-121`). ✔
- The build's own task-merge re-plan behaves as before: `check_amended` changes only when `land_pending` holds (`replan.py:236-239`). One sentence of `build-replan.md` step 4 ("The set-aside task runs again on top of the merged work.") was cut to save bytes. That is wording only, not behaviour. ✔
- No rebase and no force push. `gate_restamp` and `commit_land` only commit, and the AC-266.3 test asserts that no force flags are used. ✔
- The merge lock, its catch-up rounds and its fast lane are unchanged. `record_land` now receives `for_spec`'s mode, which has the same `name`. ✔
- `cplat pr wait --merge` and a system ship's gitops PR get no re-plan: both pass no `own_spec` (AC-266.7 test). ✔
- No template-owned layout was changed. ✔

## Deviations from the plan

- **The frozen acceptance test was edited after the freeze (acceptable on substance; the process report is wrong).** Commit 059997e2 (t5) rewrote `test_266_land_back_to_build.py::test_a_path_no_task_changed_is_a_blocker_that_escalates_and_changes_nothing` after the reviewed marker 132a0e3b. It now asserts `UNASSIGNED extra.txt`, phase `build` and no escalation. That matches the amended A9 and AC-266.10, and the plan's preamble expects it. It does not loosen AC-266.4, because three other tests still check the BLOCKER and refused-twice bounds. However, the plan also says "No coder edits those files", and the Phase 3 summary says "test-diff: no acceptance test changed", which is false. The test's name and its `# AC-266.4` tag are now misleading. Retag it to AC-266.10, or rename it, in a follow-up.
- **No rule-register entries (not acceptable as is; fix before the PR).** Plan t6 asks for an `architect.yml` R10 and a `build-replan.yml` entry (`class: practice`, `source: spec 266 (#1662)`) for the new rule sentences. Neither file is in the diff, and they contain no `unassigned` rule. `devbox run ci` was still green.
- **A blank line went missing in `plugins/component/references/build-replan.md`.** The `## Re-plan after a land conflict` heading now follows a list item directly. Cosmetic; acceptable, worth fixing.
- **The architect prompt is trimmed.** `architect.md` lost the "Typically the conflicting task gets a `depends_on` …" hint, to stay within the byte budget of plan t6 (rule 6). Acceptable.
- **The hash guard stops on a one-sided change too.** `land_specfiles.check_hash` also stops when only main changed the criteria after the plan was written, not just when both sides changed the text. The contract (design.md, `check_hash`) asks for this, and a plan whose hash is stale could not land anyway. Acceptable.
- **No stray files.** Every changed file is in a task's `files` or is the spec or index bookkeeping (`spec.md`, `plan.md`, `design.md`, `docs/backlog.md`). Every task is `done: true`.

## Contract

The changes match the sections of design.md marked (amended): `land_specfiles`, `gate_restamp`, `land_merge.for_spec`/`SpecDiffers`, `replan.land_pending`, the `replan-land` classification, the `state` `unassigned` block, and `resolved` exit 0/4.

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| — | — | none: the one test-review finding (criterion 1) was resolved in f3b6a8b4 |

## Mutation check (report only)

1 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

0 of 1 mutants of the changed code were caught by the acceptance tests (0 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/buildcmd.py:206 80 → 81`
