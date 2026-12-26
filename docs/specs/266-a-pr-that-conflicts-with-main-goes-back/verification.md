# Verification — 266 A PR that conflicts with main goes back to re-plan

**Result:** pass
**Commit:** 2e45cb6a · **Base:** 67b19fa7 (the last `main` commit on the branch; `git merge-base main HEAD` = 9524cb8f because the local `main` ref is stale and would add specs 262/263/267/268 to the diff) · **Trace:** 7/7 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-266.1 | met | `tests/cplat/test_266_land_back_to_build.py::test_a_conflict_in_a_hand_written_file_sends_the_ship_back_to_the_build`, `::test_the_ship_state_holds_the_build_phase_and_the_paths_and_no_escalation`, `::test_every_unsettled_path_is_named_and_a_generated_file_is_not` | `scripts/cplat/ship.py:1833` (Unresolvable with paths → `land_replan.back_to_build`), `scripts/cplat/ship.py:3170` (exit 3), `scripts/cplat/land_replan.py:59`, `scripts/cplat/land_merge.py:484` (paths, merge aborted at `_abort`) | Tests assert exit 3, the exact last line, nothing merged or pushed, no `MERGE_HEAD`, clean tree, phase `build`, paths recorded, no `escalated`, and that the backlog index is not named. Specs 171/184 tests now take the ship branch of this supersession (`tests/cplat/land184_world.py:129`). |
| AC-266.2 | met | `::test_replan_land_reopens_the_tasks_of_the_conflicting_path_only`, `::test_the_architect_gets_the_land_conflict_as_a_pending_re_plan`, `::test_a_path_no_task_lists_reopens_the_task_the_commit_subject_names`, `::test_a_re_plan_that_changes_more_than_the_open_tasks_files_is_refused` (2 cases), `::test_a_re_plan_that_keeps_the_reopened_task_done_is_refused`, `tests/cplat/test_build_replan_docs.py::test_land_conflict_prompts_point_to_the_land_replan` | `scripts/cplat/land_replan.py:202` (`start`, A9 at `:145`, `done` edit at `:161`), `scripts/cplat/replan.py:239` (`check_amended` for land tasks), `scripts/cplat/buildcmd.py:293` | Only t1 reopened, t2 stays done with identical commits, nothing committed before acceptance; a title change, a done task's `files` change and keeping `done` are refused (exit 1, HEAD unchanged). "Without asking the person" is prompt behaviour (`plugins/component/references/build-replan.md` "Re-plan **without asking the user**", `build.md` 2.4a trigger); judged by reading, not pinned, per the no-wording-test rule (spec 168/180). |
| AC-266.3 | met | `::test_an_accepted_re_plan_merges_main_and_takes_mains_version_of_the_paths`, `::test_state_names_the_re_plan_as_a_land_re_plan`, `::test_the_rebuilt_pr_is_pushed_without_force_landed_and_merges_main`, `::test_the_run_records_the_land_re_plan_and_the_pr_body_block_renders_it`, `::test_the_pr_block_names_the_land_re_plan_with_paths_and_tasks`; `tests/cplat/test_units_land_replan.py::test_verification_reopens_when_the_committed_status_is_building` | `scripts/cplat/land_replan.py:300` (`commit_land`: status `building`, merge with `take_theirs`, marker scan), `scripts/cplat/land_merge.py:470` (`take_theirs`), `scripts/cplat/units.py:416` (task and verification units reopen), `scripts/cplat/runs_built.py:281`, `scripts/cplat/ship.py:909` | Tests assert main and pre-replan head are ancestors, main's blob taken, push without any force flag, same PR (no `pr create`), land merges, merged head contains main and the rebuild, no marker line (all three markers) in the merged tree, and the block line with paths and tasks. Whole verification reruns via status `building` (spec.md asserted) and the verification unit reopening. |
| AC-266.4 | met | `::test_a_path_no_task_changed_is_a_blocker_that_escalates_and_changes_nothing`, `::test_an_aborted_re_plan_leaves_the_branch_and_escalates_naming_the_paths`, `::test_a_re_plan_whose_merge_leaves_conflict_markers_is_reset_and_escalates`, `::test_a_re_plan_refused_twice_is_aborted_and_the_branch_stays_as_it_was` | `scripts/cplat/land_replan.py:250` (BLOCKER), `:89` (`abort`), `:294` (`_fail`: reset to `pre`), `scripts/cplat/replan.py:335` | Each asserts HEAD unchanged, clean tree, phase `land`, cause `decision`, the path in `escalated` and the `STOPPED:` line. |
| AC-266.5 | met | `::test_a_second_conflict_after_a_land_re_plan_escalates_instead_of_re_planning`, `::test_the_count_of_the_run_rises_with_the_re_plan_and_a_second_conflict_stops` | `scripts/cplat/land_replan.py:64` (count ≥ 1 → escalate, `LandStop`), `scripts/cplat/ship.py:3173` (exit 1, `STOPPED:`) | Asserts one `STOPPED:` line naming the path and "one land re-plan was already made", cause `decision`, nothing merged, branch clean; count rises to 1 through the real `replan-land`. |
| AC-266.6 | met | `tests/cplat/test_266_answer.py::test_the_answer_to_a_land_conflict_stop_goes_on_from_the_build`, `::test_a_stop_recorded_by_the_land_replan_goes_on_from_build_with_the_count_reset` | `scripts/cplat/dispatch_answer.py:51` (`_land_conflict`), `:63` (`_send_back_to_build`), `:180`; `scripts/cplat/land_replan.py:98`, `:110` | Pre-spec free-text conflict reason and a recorded stopped land re-plan both give the exact line, one `Undo:`, the recorded decision, phase `build`, count 0, and the next session starts in phase `build`. |
| AC-266.7 | met | `tests/cplat/test_266_land_back_to_build.py::test_a_conflict_the_land_settles_itself_merges_without_a_re_plan`, `::test_pr_wait_merge_outside_a_ship_still_stops_for_a_hand_written_conflict`; `tests/cplat/test_266_answer.py::test_an_answer_to_a_stop_for_another_reason_still_resumes_from_its_phase`, `::test_a_conflict_wording_in_another_phase_does_not_send_the_unit_back`; settled ADR-index and register cases in `test_184_land_adr.py` / `test_184_land_rules.py` (unchanged) | `scripts/cplat/pr.py:161` (re-raises without paths), `scripts/cplat/ship.py:1834` (no paths → `CONFLICT_HINT`), `scripts/cplat/dispatch_answer.py:184` | Guard holds for generated files, `pr wait --merge` and other stops. |

## Non-goals

- No script or agent edits conflict markers: `take_theirs` takes main's whole blob (A2), and a marker line left over aborts the merge (`land_replan.py:328`). ✔
- The build's task-merge re-plan stays as it was: `replan.decide` only filters out `Replan-Kind: land` commits (`replan.py:161`), and build-kind paths keep their behaviour. ✔
- No rebase or force push. A failed re-plan resets local, unpushed commits (`git reset --hard <pre>`), and the push test asserts no force flag. ✔
- Merge lock, catch-up rounds and fast lane are unchanged. `_merge_locked` only re-raises `Unresolvable`. ✔
- `cplat pr wait --merge` and the system ship's gitops PR get no re-plan (`pr.py:161`). ✔
- No template-owned layout change. ✔

## Deviations from the plan

- t1 "Done when" said `test_171_land.py`, `test_184_land_adr.py` and `test_184_land_rules.py` pass unchanged. In 788c2518 they gained a ship branch (exit 3, `back to build:`), and `land184_world.py` got `assert_stops_or_goes_back`. None of these files is in any task's `files`. Acceptable: AC-266.1 supersedes exactly those stop clauses for a ship's land. The `pr` entry still asserts the old stop.
- `tests/cplat/support_266.py`, `test_266_*.py` are acceptance tests and are outside the task files. Acceptable.
- The plan lists `tests/cplat/test_replan.py` and `docs/rules/.../build.yml`, but neither changed. Acceptable: the `base=` trailer is covered by the land tests, and build.md's changed line needs no new register entry since rules check is green.
- `docs/rules/.../{ship,build-replan,unit-mode}.yml` lost their final newline, and `land184_world.py` has `__all__ =[`. Both are cosmetic and acceptable.
- Every task is `done: true`. ✔

## Contract

Matches `design.md`: `Unresolvable.paths`, `merge_base_into(take_theirs=)`, `unsettled_paths`, `replan-land` output and exits, `replan-commit`/`replan-abort` land branches, additive `state`/`schedule` fields, `_TRAILER` with `base=`, the run record `land_replans`, the answer line, and units `prepare`/`gate`. The marker scan checks only the `<<<<<<< ` and `>>>>>>> ` line starts, which is what design step (4) states. Conflicting merges abort before any commit, so `=======` cannot be committed from a conflict, and the AC-266.3 test checks all three markers on the merged tree.

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_266_land_back_to_build.py` | AC-266.4 | criterion: a replan-commit merge failing without markers cannot be triggered from outside. Reviewer: that branch is a design detail (`land_replan.py:326`). AC-266.4 names a BLOCKER and refused twice, and both are tested, so this is not a gap against the criterion. |
| `tests/cplat/test_266_land_back_to_build.py` | AC-266.7 | criterion: the ADR index and rule register conflicts are guarded by the 171/184 tests. Reviewer: their settled cases are unchanged and still pass (test-fast green), so the guard holds. |
| `tests/cplat/test_266_answer.py` | AC-266.6 | criterion: stop detection by mergeable CONFLICTING is untested, because the fake gh hardcodes MERGEABLE. Reviewer: this is the third detection path of the design (`land_replan.py:107`). The criterion is met through the pre-spec reason and the stopped-state paths, which are tested. Real stops whose reason lacks "conflicts with" rely on this untested path. |

## Mutation check (report only)

1 of 20 mutants tested in 86 s (time budget of 90 s, `--budget`); the score covers the tested ones.

0 of 1 mutants of the changed code were caught by the acceptance tests (0 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/buildcmd.py:98 return value → None`
