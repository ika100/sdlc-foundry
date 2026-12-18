# Verification — 254 Approve and ship overlaps the spec landing

**Result:** pass
**Commit:** 49ad9f4d · **Base:** dcd990d8~1 (acceptance tests in dcd990d8) · **Trace:** 14/14 criteria named by tests, none missing · test-fast green (test_178_landing and test_159_batch_units flaky, green alone and on a 3x repeat) · `cplat spec check` OK

Third cycle. Since the last report (021fa383) only `spec.md` and `plan.md` changed: the user re-approved the spec after the AC-254.1/.6 split (2026-12-18), `plan.md` carries the new `spec_hash` and the spec is `building`. `git diff 021fa383..HEAD` touches no code or test, so the verdicts below carry over. AC-254.6 was checked again against the current wording.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-254.1 | met | `tests/cplat/test_254_prompts.py::test_f_offers_the_four_options_in_order_ac_254_1` | `plugins/component/commands/spec.md:62` | the four labels in the stated order; `test_149_decide_by_default.py` pins the same line |
| AC-254.13 | met | `tests/cplat/test_254_prompts.py::test_approve_only_runs_todays_path_in_the_foreground_ac_254_13`, `tests/cplat/test_254_land.py::test_a_foreground_land_without_a_record_or_ship_run_is_the_catch_up_land_ac_254_12` | `plugins/component/commands/spec.md:25-30,62`; `scripts/cplat/spec_pr.py:219-261` | guard: A is unchanged; a land without flags, record or ship state is CATCH_UP with no `before_merge` |
| AC-254.2 | met | `tests/cplat/test_254_land.py::test_detach_publishes_approves_marks_ready_and_does_not_wait_ac_254_2`, `::test_detach_writes_the_record_of_the_land_ac_254_2`, `::test_detach_of_a_spec_that_is_not_approved_exits_1_and_starts_nothing_ac_254_2`, `::test_detach_that_cannot_spawn_says_so_and_leaves_no_record_ac_254_2`; `tests/cplat/test_254_land_bg.py::test_start_*_ac_254_2`; `tests/cplat/test_spec_pr.py::test_detach_records_the_land_and_waits_for_nothing_ac_254_2` | `scripts/cplat/spec_pr.py:214-216,243-250`; `scripts/cplat/spec_land_bg.py:51-59,83-92` | exact `spec PR <url>: landing in the background (pid <pid>, log <log>)` line, spawn argv, record with pid and log, zero `pr.wait` calls in the foreground; 15 s bound: see Departures |
| AC-254.3 | met | `tests/cplat/test_254_prompts.py::test_approve_and_ship_lands_with_detach_then_follows_ship_md_at_once_ac_254_3` | `plugins/component/commands/spec.md:62`; `scripts/cplat/ship.py:418-466` | after `--detach`, F follows `commands/ship.md` with no `cplat next` and no question; ship start does not wait for the spec PR |
| AC-254.4 | met | `tests/cplat/test_254_land_merge.py::test_a_remote_land_merges_and_deletes_the_remote_branch_but_no_local_step_runs_ac_254_4`, `::test_cleanup_without_the_local_steps_deletes_only_the_remote_branch_ac_254_4`, `::test_a_conflict_the_land_would_regenerate_in_the_checkout_stops_a_remote_land_ac_254_4`, `::test_wait_of_an_already_merged_pr_in_remote_mode_leaves_the_checkout_alone_ac_254_4`; `tests/cplat/test_254_land.py::test_background_waits_and_merges_in_remote_mode_with_a_pre_merge_check_ac_254_4`, `::test_background_runs_no_git_command_that_moves_the_checkout_ac_254_4` | `scripts/cplat/land_merge.py` (`REMOTE`, `cleanup(local=)`, `_not_local`); `scripts/cplat/pr.py:91`; `scripts/cplat/spec_pr.py:199-211` | real git: remote branch gone, local branch kept and checked out, HEAD unmoved |
| AC-254.5 | met | `tests/cplat/test_254_ship.py::test_the_join_runs_before_the_local_ci_and_the_first_push_ac_254_5`, `::test_the_land_phase_does_not_push_local_commits_before_the_join_ac_254_5`; `tests/cplat/test_254_join.py::test_the_join_pushes_nothing_ac_254_5`, `::test_a_land_in_progress_is_waited_for_then_joined_ac_254_5`, `::test_a_remote_branch_that_stays_stops_the_join_after_the_wait_ac_254_5`; `tests/cplat/test_spec_pr.py::test_overlap_push_without_a_record_refuses_plan_commits_ac_254_5` | `scripts/cplat/ship.py:823-825,1849-1851`; `scripts/cplat/spec_land_join.py:91-117`; `scripts/cplat/spec_pr.py:146-162` | event order `join, ci, push`; the bare origin has no `feature/<id>` after the join |
| AC-254.6 | met | `tests/cplat/test_254_join.py::test_a_merged_land_is_joined_by_merging_origin_main_into_the_branch_ac_254_6` (:59), `::test_the_join_stops_when_the_spec_on_main_is_not_the_approved_spec_ac_254_6` (:93), `::test_the_spec_folder_of_the_branch_is_kept_when_the_ship_moved_the_spec_on_ac_254_6` (:84), `::test_a_conflict_outside_the_spec_folder_stops_the_join_and_aborts_the_merge_ac_254_6` (:112), `::test_the_join_stops_on_uncommitted_changes_of_tracked_files_ac_254_6` (:104); `tests/cplat/test_254_land_merge.py::test_merge_base_into_*_ac_254_6` | `scripts/cplat/spec_land_join.py:104-113`; `scripts/cplat/land_merge.py` (`merge_base_into`) | fetch, merge commit with the plan commit as first parent (no rebase, no push, no force), stop on a foreign conflict. The spec check compares the blob of `origin/main:spec.md` with the land's pushed head (`spec_land_join.py:105-108`), not with the branch tip: see Departures |
| AC-254.14 | met | `tests/cplat/test_254_land_merge.py::test_regenerate_keeps_its_behaviour_on_top_of_merge_base_into_ac_254_14` | `scripts/cplat/land_merge.py` (`regenerate` calls `_merge_base`) | guard; the existing regeneration tests pass unchanged |
| AC-254.7 | met | `tests/cplat/test_254_recovery.py::test_a_foreground_land_of_a_building_spec_with_a_record_recovers_ac_254_7`, `::test_a_foreground_land_of_a_building_spec_without_a_record_still_refuses_ac_254_7`; `tests/cplat/test_254_ship.py::test_a_spec_pr_that_did_not_land_stops_the_build_pr_with_the_exact_line_ac_254_7`, `::test_a_stopped_join_in_pr_pushes_nothing_prints_stopped_and_exits_1_ac_254_7`; `tests/cplat/test_254_join.py::test_a_land_that_did_not_merge_stops_the_join_with_the_last_result_line_ac_254_7`, `::test_a_dead_land_process_without_a_log_says_it_ended_without_a_result_ac_254_7`, `::test_a_closed_pr_stops_the_join_ac_254_7`; `tests/cplat/test_254_next.py` (all); `tests/cplat/test_254_land.py::test_a_foreground_land_beside_a_record_uses_remote_mode_ac_254_7` | `scripts/cplat/spec_pr.py:214-216` (`_landable`), `:224`, `:300`; `scripts/cplat/ship.py:2923-2927`; `scripts/cplat/spec_land_join.py:65-66`; `scripts/cplat/spec_land_bg.py:144-184`; `scripts/cplat/nextstate.py` (`_one_stop_per_spec`); `scripts/cplat/nextquestions.py` (`spec-land`) | exact `STOPPED: spec PR <url> did not land: <line>`, local commits kept, nothing pushed, one `cplat next` item whose choice lands in the foreground then resumes the ship |
| AC-254.8 | met | `tests/cplat/test_254_land.py::test_set_status_away_from_approved_stops_the_background_land_ac_254_8`, `::test_the_pre_merge_check_of_the_background_land_is_the_changed_check_ac_254_8`, `::test_set_status_building_keeps_the_land_going_ac_254_8`, `::test_approve_deletes_a_stale_record_ac_254_8`; `tests/cplat/test_254_land_bg.py::test_unchanged_*_ac_254_8`, `::test_stop_*_ac_254_8`; `tests/cplat/test_254_ship.py::test_a_phase_change_after_the_spec_changed_stops_with_the_reason_ac_254_8`; `tests/cplat/test_254_join.py::test_a_stopped_land_stops_the_join_with_the_changed_reason_ac_254_8` | `scripts/cplat/spec.py:1886-1887,1921-1927`; `scripts/cplat/spec_land_bg.py:109-134`; `scripts/cplat/spec_land_join.py:42-47`; `scripts/cplat/ship.py:516` | live pid killed, `before_merge` refuses, next step prints `STOPPED: spec <id> changed while landing: approve it again` |
| AC-254.9 | met | `tests/cplat/test_254_prompts.py::test_b_commits_then_asks_f_before_it_publishes_ac_254_9`, `::test_f_publishes_only_for_change_and_review_ac_254_9`, `::test_f_publishes_a_draft_that_was_never_published_before_change_or_review_ac_254_9` | `plugins/component/commands/spec.md:38,62` | one push on both approve paths; the journey sentence: see Departures |
| AC-254.10 | met | `tests/cplat/test_254_prompts.py::test_a_spec_with_open_questions_is_published_as_today_ac_254_10`, `::test_the_options_are_offered_once_in_f_for_every_spec_ac_254_10` | `plugins/component/commands/spec.md:38,57,62` | |
| AC-254.11 | met | `tests/cplat/test_254_prompts.py::test_approve_and_ship_asks_no_ship_question_and_runs_no_cplat_next_round_ac_254_11`; `tests/cplat/test_254_land.py::test_detach_returns_after_the_publish_with_no_second_question_ac_254_11` | `plugins/component/commands/spec.md:62`; `scripts/cplat/spec_pr.py:243-250` | the 20 s bound: see Departures |
| AC-254.12 | met | `tests/cplat/test_254_land.py::test_overlap_off_lands_in_the_foreground_with_catch_up_and_no_record_ac_254_12`; `tests/cplat/test_254_land_bg.py::test_the_overlap_switch_is_off_only_for_zero_ac_254_12`; `tests/cplat/test_254_prompts.py::test_the_detach_command_is_the_same_with_the_overlap_off_ac_254_12` | `scripts/cplat/spec_land_bg.py:33-34`; `scripts/cplat/spec_pr.py:226-229` | exact first line, CATCH_UP, no record, no spawn |

## Departures

- AC-254.2, .9, .11 judged `met` without a test of the time bound or the journey sentence: these are run-record measurements of a journey that cannot exist before the release (practice of specs 244, 250, 252). The tests assert what makes them hold; measure them in the next recorded journey.
- AC-254.6 judged `met` although its wording says the spec "reads the same on `origin/main` and on the branch" and the join compares `origin/main` with the land's pushed head. Reason: build Phase 0 commits `status: building` on the branch before any join, so the literal comparison would stop every build. `design.md:9` records the departure, and the comparison proves what the criterion is there for: the spec that landed is the spec the ship built against (`test_the_join_stops_when_the_spec_on_main_is_not_the_approved_spec_ac_254_6`). The user re-approved the spec on 2026-12-18 knowing the earlier verification, which named this same departure ("the code and verification already pass"). The wording is still open as a finding (below). Reword it in a follow-up amend.
- Mutation results not read: the caller runs the mutation check in the background.

## Non-goals

No change to `/system:spec` or `/system:plan`, to the dispatcher's unattended spec path, or to how the spec PR merges (squash with its checks, no auto-merge). The spec PR holds only `docs/specs/<id>/` (`spec_pr._push`; the recovery pushes only the recorded head). No template-owned layout change. ✔

## Deviations from the plan

- The last cycle's blocking deviation is resolved: the spec is re-approved (now `building`), `plan.md` carries `spec_hash: bef771060a99`, and `cplat spec check` passes.
- `tests/cplat/test_254_*.py`, `tests/cplat/support254.py`, `tests/cplat/test_254_recovery.py`: in no task's `files`; these are acceptance tests from the red step and the review fix. Acceptable.
- `docs/adr/157-spec-land-overlaps-the-ship.md`: in no task's `files`, but the design asks for it. Acceptable.
- `plugins/component/references/build-test-approval.md` and `ship-land-red.md`: trimmed to stay under the rules baseline, in no task's `files`; the result words are kept. Acceptable.
- `scripts/cplat/spec_pr.py:300`: a `--detach` of a spec that is not approved prints `fix: None` after the message. Exit 1 and the message are unchanged. Cosmetic; acceptable.
- Every task is `done: true`. The contract matches `design.md`, apart from the AC-254.6 departure above. There is no `ux.md`.

## Contract

Matches `design.md`. ✔

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_254_prompts.py` | assertions kept | an `# interface:` marker comment on a pinned cplat command literal, required by the sentence-pin check | no: no assertion changed |

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_254_join.py` spec-folder tests (`test_the_spec_folder_of_the_branch_is_kept_when_the_ship_moved_the_spec_on_ac_254_6`, `test_the_join_stops_when_the_spec_on_main_is_not_the_approved_spec_ac_254_6`) | AC-254.6 | criterion: the current spec.md still says "reads the same on `origin/main` and on the branch", but the design keeps the branch copy at `building` and the test asserts `status: building` after the join. Reword AC-254.6 to "the spec on `origin/main` is the spec the land pushed". |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
