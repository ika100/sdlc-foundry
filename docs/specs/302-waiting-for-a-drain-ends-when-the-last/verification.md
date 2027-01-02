# Verification — 302 Waiting for a drain ends when the last unit has ended

**Result:** pass
**Commit:** 2ffce52b · **Base:** 02c29059 (build from e5b4b7d8) · **Trace:** 6/6 criteria named by tests (`tests/cplat/test_302_drain_wait.py`)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-302.1 | met | `tests/cplat/test_302_drain_wait.py::test_a_drain_that_is_already_over_returns_at_once_without_a_dispatcher_ac_302_1`, `::test_the_same_output_and_exit_while_a_dispatcher_process_runs_ac_302_1`, `::test_it_lists_the_ended_units_one_line_each_and_exits_0_also_for_an_escalation_or_failure_ac_302_1`, `::test_a_stuck_unit_counts_as_escalated_and_any_other_outcome_as_failed_ac_302_1`, `::test_the_time_has_the_date_in_front_when_it_is_not_today_ac_302_1`, `::test_the_wait_returns_within_30_seconds_after_the_last_unit_ended_ac_302_1`, `::test_an_escalation_does_not_end_the_wait_and_stays_unseen_for_dispatch_wait_ac_302_1`, `::test_a_drain_wait_ends_when_the_last_remote_claim_reported_ac_302_1`, `::test_pause_is_a_detached_wait_under_headless_only_with_wait_ac_302_1` | `scripts/cplat/dispatch.py:407` (`_pause`, record `dispatch pause --wait` at :430), `scripts/cplat/dispatch_drain_wait.py:53` (loop, POLL 2 s, DRAINED at :65-66, no event reads), `scripts/cplat/dispatch_drain.py:22-34` (`how`/`line`), `:67` (`ended`), `:94` (`when`), `scripts/cplat/waitdetach.py:95` | exact lines, exit 0 on escalated/failed, `<= 30` s asserted, escalation stays unseen (later `dispatch wait` exits 1 with it) |
| AC-302.2 | met | `::test_a_drain_that_is_not_over_ends_with_timeout_and_exit_2_ac_302_2`, `::test_the_same_command_waits_again_for_the_same_drain_with_all_its_ended_units_ac_302_2`, `::test_the_time_limit_is_540_by_default_and_1_to_7200_are_allowed_ac_302_2`, `::test_a_drain_wait_on_a_remote_claim_times_out_with_its_lease_line_ac_302_2` | `scripts/cplat/dispatch_drain_wait.py:73-76`, `scripts/cplat/dispatch.py:390` (range), `scripts/cplat/dispatch_view.py` `open_lines` | TIMEOUT line, open unit line, drain keeps `paused == "drain"` and its `since`, second call lists ended units from the drain's start |
| AC-302.3 | met | `::test_no_dispatcher_for_60_seconds_ends_with_gone_the_open_and_the_ended_units_ac_302_3`, `::test_a_dispatcher_that_is_back_within_the_minute_does_not_end_the_wait_ac_302_3`, `::test_a_drain_lifted_before_it_is_over_ends_with_lifted_and_exit_1_ac_302_3[resume,pause,build]`, `::test_a_drain_lifted_and_begun_again_is_another_drain_ac_302_3`, `::test_a_remote_claim_counts_as_an_open_unit_and_then_as_an_ended_one_ac_302_3`, `::test_wrong_use_exits_1_names_the_use_and_begins_no_drain_ac_302_3` | `scripts/cplat/dispatch_drain_wait.py:63-64` (LIFTED), `:67-72` (GONE, 60 s clock reset on loop), `scripts/cplat/dispatch.py:390-412` (checks before `dispatch_policy.load`/`ds.pause`) | 60 <= t < 70 asserted; wrong use: exit 1, stderr line, empty stdout, no `paused`/`drain` in state |
| AC-302.4 | met | `::test_wait_ends_with_idle_and_the_drain_when_it_is_over_although_the_queue_is_full_ac_302_4`, `::test_wait_lists_the_ended_units_after_the_first_line_ac_302_4`, `::test_wait_returns_within_30_seconds_when_the_drain_becomes_over_ac_302_4`, `::test_an_escalation_not_shown_yet_still_ends_the_wait_first_with_exit_1_ac_302_4`, `::test_wait_exits_3_during_a_drain_when_the_dispatcher_is_gone_ac_302_4`, `::test_wait_settles_a_drain_itself_when_no_cycle_did_ac_302_4`, `::test_the_idle_line_has_the_date_in_front_when_the_drain_ended_on_another_day_ac_302_4`, `::test_when_the_drain_is_lifted_wait_goes_on_as_a_normal_wait_ac_302_4` | `scripts/cplat/dispatch_view.py:641` (`check`: events first, IDLE drained at :656, GONE at :663), `:670` (`wait_result`, 60 s clock), `scripts/cplat/dispatch.py:357` (`_wait` passes repo, result `gone`) | "without a drain nothing changes" held by the existing `test_dispatch_view.py` and `test_282_events_dispatch.py` (green in test-fast) |
| AC-302.5 | met | `::test_status_says_since_when_a_drain_is_over_ac_302_5`, `::test_status_is_as_before_while_units_run_ac_302_5`, `::test_a_plain_pause_after_the_drain_was_over_shows_no_drained_since_ac_302_5`, `::test_the_status_line_settles_a_drain_no_cycle_settled_ac_302_5`, `::test_the_status_line_with_a_running_dispatcher_ac_302_5`, `::test_the_status_line_has_the_date_in_front_when_the_drain_ended_on_another_day_ac_302_5`, `::test_status_json_has_drained_since_as_a_utc_time_or_null_ac_302_5`, `::test_the_page_of_public_json_outputs_lists_drained_since_ac_302_5` | `scripts/cplat/dispatch_view.py:348`, `scripts/cplat/dispatch_status_text.py:184-185`, `docs/JSON-OUTPUTS.md:183`, `tests/cplat/support_json_outputs.py` (coverage document) | exact first lines; JSON null vs UTC `Z` stamp asserted by regex |
| AC-302.6 | met | `::test_drained_is_an_event_for_the_desktop_not_for_github_ac_302_6`, `::test_the_next_cycle_sends_one_notice_to_the_desktop_only_and_never_a_second_ac_302_6`, `::test_a_restart_of_the_dispatcher_sends_no_second_notice_ac_302_6`, `::test_the_notice_counts_the_ended_units_by_how_they_ended_ac_302_6`, `::test_the_cycle_that_sees_the_last_unit_end_also_sends_the_notice_ac_302_6`, `::test_the_notice_has_the_date_in_front_when_the_drain_ended_on_another_day_ac_302_6`, `::test_notify_yaml_can_set_drained_for_every_channel_ac_302_6`, `::test_in_quiet_hours_the_notice_is_delayed_to_the_end_of_the_window_ac_302_6`, `::test_a_drain_lifted_before_the_notice_was_sent_drops_it_ac_302_6`, `::test_the_notice_item_has_an_id_per_drain_in_the_notify_state_ac_302_6` | `scripts/cplat/dispatch_drain.py:103` (`notice_item`), `scripts/cplat/dispatch_notify.py:122-125`, `scripts/cplat/notify_config.py` (`EVENTS`, `DESKTOP_INSTANT`), `scripts/cplat/notify.py:173`, `scripts/cplat/dispatch_cycle.py:512` (settle before notify) | exact notice text with counts; no Slack/mail/GitHub issue by default |

## Non-goals

No second rule for "over": every reader uses `dispatch_drain.current` on the spec 282 record, `settle` and the `drained` event are unchanged (only moved before the notify pass in `run_cycle`). A drain still stops and starts nothing. No self-drain in a release, no per-unit or empty-queue notice. Units ending without a dispatcher end the wait with exit 3. No template-owned layout changed. ✔

## Deviations from the plan

- `tests/cplat/test_273_console_removed.py`, `tests/cplat/test_dispatch_notify.py`, `tests/cplat/test_notify.py` changed outside every task's `files`: equality guards on `KINDS`/`SYSTEM_KINDS`/`EVENTS` gain `drained`; acceptable, the spec requires the new event and nothing is loosened.
- `tests/cplat/test_302_drain_wait.py` `DRAIN_PAGE` and `design.md` Contract: backticks around `drained_since` (the pending test-review correction, design kind); acceptable, the same row in the format the page parser requires, not looser.
- `scripts/cplat/dispatch_view.py` module docstring line 5 still lists `wait_result` with exits 0/1/2 only, and the `wait_result` docstring says exit 3 needs a repo while `_drain_gone` does not check for one; acceptable, the only caller (`dispatch.py:362`) passes the repo.
- Every task has `done: true`; the contract in `design.md` matches the code. No `ux.md`.

## Contract

Matches `design.md` (error lines, result table order, run record words `reached`/`lifted`/`timeout`/`gone`, `drained_since` field, notice item and id). ✔

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `tests/cplat/test_302_drain_wait.py::test_the_page_of_public_json_outputs_lists_drained_since_ac_302_5` | AC-302.5 | design: `DRAIN_PAGE` row needs backticks around `drained_since`, as the page parser requires; applied in build commit (HEAD), same row content, not looser |

## Mutation check (report only)

4 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

4 of 4 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
