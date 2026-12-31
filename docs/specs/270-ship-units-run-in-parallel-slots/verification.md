# Verification — 270 Ship units run in parallel slots

**Commit:** e6d9171d · **Base:** d321a415 · **Trace:** 12/12 criteria named by tests (missing: none)

This review covers the build after the land re-plan (t1–t4, t9–t13 re-done on the merged `main`). Only spec 270's work is judged; the
other specs that came in from `main` are not. Test files are under `tests/cplat/`: `ss` = `test_270_ship_slots_acceptance.py`,
`pu` = `test_270_parallel_units_acceptance.py`, `hl` = `test_270_host_load_acceptance.py`, `tw` = `test_270_test_workers_acceptance.py`.
Code is under `scripts/cplat/`.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-270.1 | met | `ss::test_a_cycle_starts_ship_slots_ship_units_each_in_its_own_worktree_and_holds_the_next_ac_270_1`, `ss::test_status_shows_ship_units_k_of_n_and_the_json_object_ac_270_1`, `ss::test_ship_slots_above_slots_is_refused_ac_270_1`, `ss::test_ship_slots_must_be_an_integer_from_1_to_slots_ac_270_1`, `ss::test_status_slots_ship_object_without_ship_slots_is_one_unit_ac_270_1`, `pu::test_busy_names_the_holders_once_the_cap_is_reached_ac_270_1` | `dispatch_policy.py:248`, `dispatch_slots.py:58`, `dispatch_slots.py:185`, `dispatch_cycle.py:202`, `dispatch_cycle.py:227`, `dispatch_cycle.py:317`, `dispatch_view.py:151`, `dispatch_status_text.py:164` | two units, different cwd and branch, both alive; the third is held `ship-busy` naming both; a second cycle starts nothing; `ship units: 0 of 2`, then `2 of 2`; `slots.ship` the same in status and plan; `ship_slots: 3 is not allowed (allowed: an integer 1..2)`; 0, bool and string refused |
| AC-270.2 | met | `ss::test_without_ship_slots_one_ship_unit_runs_and_ship_busy_names_it_ac_270_2`, `ss::test_without_ship_slots_status_has_no_ship_units_line_ac_270_2` | `dispatch_policy.py:52` (default 1), `dispatch_slots.py:84`, `dispatch_slots.py:236` (no reservation without a holder), `dispatch_status_text.py:166` | guard: one unit, the detail is exactly `spec-007.1`, no `ship units:` line |
| AC-270.3 | met | `ss::test_two_units_at_once_run_apart_and_both_ship_ac_270_3`, `pu::test_two_worktrees_get_two_short_private_temp_dirs_ac_270_3`, `pu::test_unit_env_keeps_existing_git_config_entries_and_turns_gc_off_ac_270_3`, `pu::test_git_under_the_unit_env_runs_no_automatic_gc_ac_270_3`, `pu::test_shared_lock_sees_a_ref_lock_of_the_shared_git_dir_but_not_the_own_one_ac_270_3`, `pu::test_a_ref_lock_of_another_unit_is_waited_out_with_backoff_ac_270_3`, `pu::test_a_ref_lock_held_for_more_than_30_seconds_fails_with_the_git_error_ac_270_3` | `dispatch_isolation.py:18`, `dispatch_isolation.py:23`, `dispatch_units.py:259`, `dispatch_units.py:276`, `dispatch_units.py:1076`, `detached_runs.py:26` (`make_tmp`) | two units at once: their own TMPDIR, worktree, git dir, unit run state, result file and pid; both alive together, then both end `done`, which is what each gives alone with this fixture. Ports are not asserted: the design (Decisions) records the port pick as per worktree already, and the worktrees differ |
| AC-270.4 | met | `ss::test_a_spec_whose_plan_files_overlap_a_running_unit_is_held_overlaps_ac_270_4`, `ss::test_the_overlap_detail_names_at_most_three_sorted_paths_ac_270_4`, `ss::test_a_directory_entry_overlaps_the_files_below_it_ac_270_4`, `ss::test_a_spec_without_a_plan_is_not_held_for_overlap_ac_270_4`, `ss::test_the_overlap_hold_ends_when_the_overlapping_unit_ends_ac_270_4`, `pu::test_plan_files_are_the_files_of_tasks_not_done_ac_270_4`, `pu::test_overlapping_matches_files_directories_and_globs_ac_270_4`, `pu::test_a_unit_that_ended_no_longer_holds_an_overlap_ac_270_4` | `dispatch_slots.py:61`, `dispatch_slots.py:97`, `dispatch_slots.py:130`, `dispatch_ready.py:31`, `dispatch_ready.py:79`, `dispatch_cycle.py:209` | `held: overlaps (spec-007.1: src/shared.py)`; a later spec without overlap starts; at most 3 sorted paths; a directory entry matches; a spec without a plan starts; the hold ends with the unit |
| AC-270.5 | met | `pu::test_a_land_finding_main_moved_merges_main_into_the_branch_and_checks_that_head_ac_270_5`, `pu::test_a_land_conflicting_with_main_is_never_resolved_by_hand_ac_270_5` | `land_merge.py` (ADR-089, spec 266; not changed by spec 270) | guard: the merged head holds main's change and the checks ran on it; a conflict raises `Unresolvable`, leaves no conflict markers and leaves HEAD unchanged |
| AC-270.6 | met | `pu::test_a_lock_in_another_worktrees_git_dir_does_not_block_this_one_ac_270_6`, `pu::test_a_unit_writes_only_its_own_git_dir_and_branch_refs_ac_270_6`, `pu::test_a_ref_lock_of_another_branch_does_not_block_this_units_commit_ac_270_6`, plus the two AC-270.3 lock tests | `gitlock.py:19`, `gitlock.py:91`, `core.py:310` | guard: another git dir's `index.lock`/`HEAD.lock` and another branch's ref lock do not block a commit; the other git dir and branch stay byte-identical; a shared ref lock is waited out with 1+2+4+8 s (under 30 s), then the git error |
| AC-270.7 | met | `ss::test_a_ship_unit_starts_only_if_the_daily_limit_minus_the_running_estimates_covers_it_ac_270_7`, `ss::test_a_roomy_daily_limit_starts_both_ship_units_ac_270_7`, `ss::test_in_mode_plan_at_the_stop_level_no_new_unit_starts_and_running_units_finish_ac_270_7` | `dispatch_slots.py:233`, `dispatch_cycle.py:212`, `dispatch_cycle.py:247` (gate hold), `dispatch_gate.py:169` | cost: 10 − 6 reserved < 6 holds the second as `budget` (`daily budget …`); 20 starts both. Plan: at 85 % five-hour use nothing starts, both running units stay alive and end `done`, and the next cycle still starts nothing |
| AC-270.8 | met | `ss::test_under_pace_pressure_a_cycle_starts_fewer_ship_units_ac_270_8`, `ss::test_under_the_week_target_the_cycle_starts_all_ship_units_ac_270_8`, `ss::test_the_pace_exposes_the_weekly_burn_in_points_per_hour_ac_270_8`, `ss::test_a_projection_over_the_week_target_lowers_the_ship_cap_to_one_ac_270_8`, `ss::test_a_projection_under_the_week_target_keeps_the_cap_ac_270_8`, `ss::test_status_names_the_pace_reason_in_the_ship_units_line_ac_270_8` | `dispatch_pace.py:131`, `dispatch_pace.py:203`, `dispatch_slots.py:200`, `dispatch_status_text.py:168` | cap 1 with `cap_reason: pace`; one unit started of three; `ship units: 1 of 3 (pace)` in status; the running unit is not stopped; under the target all three start |
| AC-270.9 | met | `pu::test_a_ship_busy_hold_becomes_one_wait_record_when_it_ends_ac_270_9`, `pu::test_other_hold_reasons_are_not_waits_ac_270_9`, `pu::test_a_changed_reason_closes_one_wait_and_opens_another_ac_270_9`, `pu::test_a_gap_of_more_than_15_minutes_closes_the_wait_at_the_last_cycle_that_saw_it_ac_270_9`, `pu::test_a_wait_across_local_midnight_is_split_there_ac_270_9`, `pu::test_the_wait_follow_up_helper_buffers_a_dispatch_wait_record_ac_270_9`, `pu::test_the_report_has_per_day_shipped_specs_mean_running_and_wait_hours_ac_270_9`, `pu::test_the_report_text_lists_the_parallel_ship_days_ac_270_9` | `dispatch_waits.py:31`, `dispatch_cycle.py:559`, `runs.py:785`, `runs_report.py:609`, `runs_report.py:660` | per day: shipped 2 (259, 260), mean 1.42 at once, `ship-busy 4.0 h`, `overlaps 1.5 h`, the other repo's wait left out, `at once –` on a day without ships |
| AC-270.10 | met | `ss::test_a_live_claim_counts_against_ship_slots_like_a_local_unit_ac_270_10`, `ss::test_a_spec_overlapping_a_claimed_items_plan_files_is_held_overlaps_ac_270_10`, `ss::test_an_expired_or_reported_claim_counts_for_nothing_ac_270_10` | `dispatch_slots.py:149`, `dispatch_slots.py:175`, `dispatch_slots.py:192` | claims read from spec 265's store (`dispatch_claims.live`); `ship units: 1 of 2`, `claims: 1`; only N − 1 local starts and the next is held naming `spec-260`; `overlaps (spec-260: src/shared.py)`; an expired or reported claim frees the slot and the hold |
| AC-270.11 | met | `hl::test_a_busy_load_holds_the_next_ready_item_and_starts_nothing_ac_270_11`, `hl::test_a_busy_host_leaves_later_items_in_the_queue_without_a_start_ac_270_11`, `hl::test_too_little_free_memory_holds_a_start_ac_270_11`, `hl::test_a_load_equal_to_the_cap_is_busy_and_below_it_a_unit_starts_ac_270_11`, `hl::test_a_busy_host_never_stops_a_running_unit_ac_270_11`, `hl::test_the_default_load_cap_is_the_number_of_cpu_cores_ac_270_11`, `hl::test_a_busy_host_holds_a_fix_start_too_ac_270_11`, `hl::test_a_busy_host_holds_a_filler_only_start_too_ac_270_11`, `hl::test_status_shows_the_host_line_after_the_slots_line_ac_270_11`, `hl::test_status_json_has_the_host_object_ac_270_11`, `hl::test_bad_host_policy_values_are_refused_ac_270_11` | `host_load.py:73`, `host_load.py:92`, `dispatch_cycle.py:93`, `dispatch_cycle.py:263`, `dispatch_cycle.py:356`, `dispatch_cycle.py:484`, `dispatch_view.py:356`, `dispatch_status_text.py:171`, `dispatch_policy.py:290` | `held: host busy (load 14.2 of 12, 18.4 GiB free)`, nothing started, later items queue unheld, a running unit stays alive, the hold ends with the load; defaults are the CPU cores and 4 GiB; `host: load 3.2 of 12, 18.4 GiB free` after `slots:`. At exactly `min_free_memory` free the code starts (`free < min` is busy) where the criterion says "above"; no test pins that point, and a measured float hardly ever equals it (deviation below) |
| AC-270.12 | met | `tw::test_the_budget_is_the_environment_value_else_the_cpu_cores_ac_270_12`, `tw::test_a_run_takes_budget_divided_by_the_running_test_runs_and_at_least_one_ac_270_12`, `tw::test_there_is_no_floor_of_four_workers_any_more_ac_270_12`, `tw::test_the_four_unit_host_stays_within_the_budget_ac_270_12`, `tw::test_a_run_waits_for_its_share_until_another_run_ends_ac_270_12`, `tw::test_a_run_that_waited_ten_minutes_starts_with_one_worker_ac_270_12`, `tw::test_quiet_gives_the_script_its_share_as_test_fast_workers_ac_270_12`, `tw::test_the_same_run_ends_the_same_idle_or_with_four_units_testing_ac_270_12`, `tw::test_ci_local_sizes_pytest_by_the_share_ac_270_12`, `tw::test_a_test_is_not_hung_while_the_log_still_grows_ac_270_12`, `tw::test_a_detached_run_is_not_stalled_while_the_log_grows_ac_270_12` | `quiet_limit.py:169`, `quiet_limit.py:177`, `quiet_limit.py:191`, `quiet_limit.py:293`, `quiet_limit.py:320`, `quiet_limit.py:363`, `quiet.py:128`, `quiet.py:185`, `quiet.py:197`, `quiet.py:220`, `scripts/ci-local.sh:75` | shares 12/6/3/2/1/1; four runs together stay at or under 12; a run waits until a share is free; after the wait cap (600 s) it starts with 1 worker; test-fast, quality and ci get `TEST_FAST_WORKERS`; same exit code and output idle and with 4 units testing; neither `Hung` nor `Stalled` while the log grows, and both once it stops |

## Non-goals

- No merge lock across machines, no spec-number reservation, no editing of conflict markers. The merge lock, its catch-up rounds
  and its fast lane are unchanged by spec 270: the `land_merge.py` lines in the diff come from `main` (#1649), not from this spec. ✔
- Fix units: the host hold of a fix start is what AC-270.11 asks for. `dispatch_units.spawn` also gives a fix unit its own `TMPDIR`
  and `gc.auto=0` (environment only; how it runs and lands is unchanged). Acceptable.
- No template-owned layout (header, footer, navigation) changed. ✔

## Deviations from the plan

- `scripts/cplat/detached_runs.py` (`make_tmp`: one temp folder per live pid) is in no task's `files`. Acceptable: it serves the
  AC-270.3 isolation of `quiet ci` runs.
- `tests/cplat/conftest.py` (a fixed `CPLAT_HOST_PROBE`, so the suite never reads the real host load),
  `tests/cplat/test_1119_load_workers.py` (floor of 4 removed), `tests/cplat/test_ci_reuse.py`, `tests/cplat/test_184_dispatch_slots.py`
  and `tests/cplat/test_dispatch_view.py` are in no task's `files`. These are expected-value updates for the added `slots.ship`
  object, `TEST_FAST_WORKERS` and the removed floor that t13 names. Acceptable. One of them is looser:
  `test_status_shows_building_and_landing_apart` now finds `slots: … landing` in any line rather than at line 2. It is a test of
  spec 184, not of a 270 criterion.
- `scripts/cplat/land_merge.py` is listed in t5 and spec 270 does not change it, as the plan expects.
- AC-270.11: at exactly `min_free_memory` free, the code starts where the criterion's "above" would hold. Acceptable: it only
  matters on exact equality, which a measured reading hardly ever hits.
- ADR numbers: the plan's ADR-178 became ADR-183 after the merge with `main` (178 was taken there); ADR-088's amendment line,
  `docs/dispatch.md` and the fragment link ADR-183 and ADR-179. Acceptable.
- All 15 tasks are `done: true`. The spec has no `ux.md`.

## Contract

Matches `design.md`: the policy keys `ship_slots` and `host` with their error texts, the `dispatch_slots` API, remote claims read
through `dispatch_claims`, the held reasons `overlaps` and `host busy`, the `slots.ship` and `host` JSON objects, the unit
environment, shared git locks, the `dispatch-wait` follow-up record, the runs report section, the worker budget and the
growth-aware watch. ✔

## Test diff

The approved corrections to `test_270_parallel_units_acceptance.py` (two AC-270.9 check-in intervals of at most 10 min, with the
expected results unchanged), `test_270_ship_slots_acceptance.py` (`remote_claim()` writes to spec 265's claim store, with the
assertions unchanged) and `test_270_test_workers_acceptance.py` (six tests corrected) were recorded with
`cplat spec test-diff --approve`. Each still asserts its criterion as written; none is looser.

**Result:** pass

## Mutation check (report only)

5 of 20 mutants tested in 88 s (time budget of 90 s, `--budget`); the score covers the tested ones.

5 of 5 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
