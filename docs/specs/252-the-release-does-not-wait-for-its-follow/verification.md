# Verification — 252 The release does not wait for its follow-up PRs

**Result:** pass
**Commit:** d7bac155 · **Base:** d53f7336 · **Trace:** 7/7 criteria named by tests (missing: none)

Scope: the spec-252 commits (f8dde515, d366d2f7, 7547f847, fd0b8cb5, 5790ba67 and the test commits). Changes on this branch that came in from `main` (spec 245 roadmap tags in `nextstate`/`nextcmd`, the j41 "unavailable" rework in `nextquestions`/`nextscreen`, `tag_job` from #1384) are not judged here.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-252.1 | met | `tests/cplat/test_252_waiter.py::test_start_runs_one_detached_pr_wait_merge_in_the_followups_worktree_ac_252_1`, `::test_start_records_the_pr_the_pid_and_the_log_per_component_repo_ac_252_1`, `::test_a_spawn_that_fails_propagates_and_leaves_no_record_ac_252_1`; `tests/cplat/test_252_driver.py::test_the_driver_starts_one_detached_waiter_per_follow_up_pr_ac_252_1`, `::test_the_driver_does_not_await_the_merge_ac_252_1`, `::test_the_result_records_the_pr_the_waiters_pid_and_its_log_ac_252_1`, `::test_a_waiter_that_cannot_start_stops_the_component_at_the_follow_up_ac_252_1` | `scripts/cplat/sysrelease_waiter.py:36` (spawn through `detached.cplat_cmd`/`refuse_ephemeral`, own log, new session), `:64` (start + record); `scripts/cplat/sysrelease_driver.py:225-233`; `scripts/cplat/sysrelease_followup.py:70,118-126` | exact argv `cplat pr wait <url> --merge -R acme/shop-api` asserted; `run_cmd` seam refuses an awaited `followup-merge` |
| AC-252.2 | met | `tests/cplat/test_252_wait.py::test_done_names_how_many_follow_up_prs_still_merge_ac_252_2` (exact head line, `tick.slept == 0`), `::test_done_counts_only_the_follow_ups_that_still_merge_ac_252_2`, `::test_done_without_a_merging_follow_up_has_no_suffix_ac_252_2`, `::test_the_wait_ends_when_the_driver_ends_whatever_the_waiters_do_ac_252_2`; `tests/cplat/test_252_driver.py::test_issues_run_right_after_the_follow_up_without_waiting_for_its_checks_ac_252_2` | `scripts/cplat/sysrelease_wait.py:103-119`; `scripts/cplat/sysrelease_driver.py:233` | the 30 s journey bound (A2) is a run-record measurement of the next journey; see Departures |
| AC-252.3 | met | `tests/cplat/test_252_wait.py::test_merged_is_shown_only_when_github_says_so_ac_252_3`, `::test_the_driver_record_alone_never_shows_a_merged_cell_ac_252_3`, `::test_a_running_waiter_shows_merging_with_its_log_ac_252_3`, `::test_a_waiter_that_ended_without_a_merge_shows_its_last_result_and_the_url_ac_252_3`, `::test_an_unreadable_pr_state_shows_state_unknown_and_the_url_ac_252_3`; `tests/cplat/test_252_waiter.py::test_merged_on_github_is_merged_even_while_the_waiter_lives_ac_252_3` and the other `ac_252_3` tests | `scripts/cplat/sysrelease_wait.py:60-81`; `scripts/cplat/sysrelease_waiter.py:83-105` | exact cells asserted; old `follow_up_state: merged` ignored |
| AC-252.4 | met | `tests/cplat/test_252_next.py::test_its_question_asks_to_try_again_with_the_pr_wait_command_ac_252_4` (exact question and `steps`), `::test_the_screen_shows_the_follow_up_and_what_happened_ac_252_4`, `::test_collect_reads_the_follow_up_items_of_the_repo_ac_252_4`, `::test_putting_the_follow_up_off_holds_no_release_back_ac_252_4`; `tests/cplat/test_252_waiter.py::test_next_items_names_a_follow_up_that_ended_without_a_merge_ac_252_4`, `::test_next_items_is_the_same_from_the_gitops_repo_and_the_component_repo_ac_252_4`, `::test_next_items_shows_nothing_for_a_merged_merging_or_unknown_follow_up_ac_252_4` | `scripts/cplat/sysrelease_waiter.py:119-150`; `scripts/cplat/nextstate.py:425-450,599`; `scripts/cplat/nextquestions.py:99,248-251`; `scripts/cplat/nextscreen.py:38,45,197-203` | a dead waiter with no PR merge (open or closed) yields the item; merged shows nothing |
| AC-252.5 | met | `tests/cplat/test_252_start.py::test_a_component_with_an_open_follow_up_pr_is_skipped_with_its_reason_ac_252_5` (exact skip line, guard before `target`), `::test_a_merged_follow_up_pr_does_not_hold_the_next_release_back_ac_252_5`, `::test_with_every_component_held_back_nothing_is_started_ac_252_5`; `tests/cplat/test_252_waiter.py::test_open_follow_up_*_ac_252_5` | `scripts/cplat/sysrelease.py:150-153`; `scripts/cplat/sysrelease_waiter.py:108-116` | |
| AC-252.6 | met | `tests/cplat/test_252_driver.py::test_a_follow_up_pr_that_could_not_be_opened_stops_the_component_at_the_follow_up_ac_252_6`; `tests/cplat/test_252_wait.py::test_a_follow_up_pr_that_was_not_opened_ends_stopped_naming_it_ac_252_6` | `scripts/cplat/sysrelease_driver.py:220-222`; `scripts/cplat/sysrelease_followup.py:118-126` | guard |
| AC-252.7 | met | `tests/cplat/test_252_release_prompt.py::test_rule_r3_names_cplat_pr_wait_as_an_action_the_coordinator_never_takes_ac_252_7`, `::test_the_prompt_quotes_the_register_text_of_r3_ac_252_7`, `::test_the_prompt_hands_over_on_done_without_waiting_for_follow_up_prs_ac_252_7` | `plugins/system/commands/release.md:18,22,24`; `docs/rules/plugins/system/commands/release.yml:7` | structural checks of a prompt; the register entry carries the reason |

## Departures

- AC-252.2's "within 30 s of the last `wait-tag` step in a recorded journey" is judged `met` without a test of the bound: A2 defines it as a measurement from one journey's run record, which cannot exist before release. The tests assert what makes the bound hold: no follow-up wait in the driver or in `release wait` (`tick.slept == 0`, `issues` right after the PR). Measure it in the next journey.

## Non-goals

No GitHub auto-merge, branch protection or merge queue code; `/component:release` is unchanged; the follow-up PR content is unchanged and still merges only through `cplat pr wait --merge` (its checks). No template-owned layout change. ✔

## Deviations from the plan

- Every 252 commit touches only files in its task's `files`; the `tests/cplat/test_252_*.py` and `support252.py` files come from the acceptance-test commits. All five tasks are `done: true`. Acceptable.
- `test_237_driver.py`, `support237.py`, `test_237_wait.py` changed as t2/t3 direct (the awaited merge became the waiter; `follow_up_state` dropped). The edited spec-237 tests assert the new behaviour and are not looser on the 237 criteria (tag push before the follow-up, the PR is opened, the job id). Acceptable.
- `nextscreen` adds a count line `<n> release follow-up(s) not merged.` to the stopped block, beyond the design's "needs no new code"; it stops a follow-up from being counted as a stopped run. Acceptable.
- `docs/autonomy-levels.md:86` still says both commands "merge the follow-up PR", then says `/system:release` merges it in the background; the sentence contradicts itself. Minor doc wording, not a criterion; worth tidying.
- `nextscreen.py:45` `"Release","answer"` is missing a space; `nextstate.py:429` also. Cosmetic.

## Contract

Matches `design.md`: `sysrelease_waiter` signatures, seams and record keys; driver result keys `follow_up`, `follow_up_pid`, `follow_up_log` (no `follow_up_state`); the cell table; the `DONE:` suffix; the skip reason; the `follow-up` item and question. ✔

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
