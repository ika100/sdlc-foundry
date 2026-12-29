# Verification — 271 The dispatcher raises idle, slow and unanswered needs

**Result:** pass
**Commit:** e99e99a5 · **Base:** d321a415 · **Trace:** 9/9 criteria named by tests (missing: none)

Scope: only spec 271's files are judged. The diff against the base also carries the merged work of specs 272, 289 and fixes 1833, 1839, 1843 from main; those are not judged here.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-271.1 | met | `tests/cplat/test_271_watchdog_acceptance.py::test_a_need_open_for_two_hours_is_reminded_with_the_exact_text`, `::test_an_issue_need_is_named_by_its_number`, `::test_at_most_three_reminders_per_need_every_remind_after`, `::test_remind_after_comes_from_the_policy`, `::test_no_reminder_in_quiet_hours_and_one_after_the_window`, `::test_a_dropped_need_is_never_reminded`, `::test_an_answered_resumed_or_skipped_need_loses_its_reminders`, `::test_the_notify_pass_reminds_a_stuck_need_on_both_channels_and_never_twice` | `scripts/cplat/dispatch_watchdog.py:249` (`reminders`: count < 3, `remind_after`, not in quiet hours, gone need deleted), `:279` (text), `scripts/cplat/dispatch_notify.py:105-122` (`notify_pass` adds reminders, `defer`) | Asserts the exact text `reminder 1: 265-some-spec waits for you since 2026-12-21 04:05 (2.1 h)`, nothing at 1 h 59 min, ids 1,2,3,3,3 (cap 3, once per `remind_after`), quiet window delays to 07:00, and an answered need loses its record. Through the notify pass: on desktop and GitHub, once each. |
| AC-271.2 | met | `::test_idle_is_raised_after_30_minutes_of_cycles_and_not_before`, `::test_a_start_resets_the_idle_span`, `::test_idle_after_is_read_from_the_policy`, `::test_full_slots_are_not_idle`, `::test_a_ship_row_without_ship_room_does_not_count_and_ship_slots_widens_it`, `::test_a_ship_busy_item_counts_as_waiting_and_its_reason_is_named`, `::test_a_pace_band_that_caps_the_running_units_is_named_as_the_reason`, `::test_the_reasons_cover_at_most_the_first_three_waiting_rows`, `::test_the_idle_need_is_written_to_the_needs_file_until_it_closes`, `::test_each_cycle_runs_the_watchdog_and_notifies_its_need_once`, `::test_a_failing_watchdog_never_stops_the_cycle`, `::test_idle_slow_and_reminder_wait_for_the_end_of_quiet_hours` | `scripts/cplat/dispatch_watchdog.py:142-164` (`_check_idle`), `:126-139` (need), `scripts/cplat/dispatch_cycle.py:444-449` (wired after `_record`), `scripts/cplat/notify.py:538` (defer) | Asserts the exact text `idle: 1 of 4 slots used for 30 min while 1 items wait (spec-266: not started)`, nothing at 29 min, the 30 min counted again after a start, `ship_slots` honoured, `ship-busy` counted as waiting, and one notice over two cycles. |
| AC-271.3 | met | `::test_an_open_idle_need_is_closed_and_logged[...]` (empty queue, start, pause), `::test_a_hold_is_not_idle_and_raises_no_need[...]` (budget, paused, drain, usage unknown) | `scripts/cplat/dispatch_watchdog.py:151-164` | Any gate hold (`why_not` set: budget caps, plan stop level, paused, drain) ends the span and raises nothing. A closed need goes to `log` and `spans` with exact stamps. |
| AC-271.4 | met | `::test_a_unit_over_twice_the_median_is_slow`, `::test_the_baseline_is_the_last_ten_done_units_of_the_same_kind_and_mode`, `::test_slow_factor_comes_from_the_policy`, `::test_fewer_than_three_finished_units_use_the_five_hour_fallback`, `::test_a_slow_need_is_raised_once_per_unit_run`, `::test_a_paused_unit_never_raises_a_slow_need`, `::test_a_watchdog_item_is_notified_on_desktop_and_as_a_github_issue_once[slow]` | `scripts/cplat/dispatch_watchdog.py:173-184` (`_median`), `:187-200` (text), `:203-221` (`_check_slow`) | At median 1.0 h: 1.9 h raises nothing, 2.1 h raises a need. The baseline is the last 10 `done` units of the same kind and mode. The 5 h fallback reads `(usual unknown)`. Exact reason text includes phase and log. One need per unit run. |
| AC-271.5 | met | `::test_a_slow_need_closes_when_its_unit_ends[done,escalated,stuck,gone]`, `::test_the_watchdog_never_stops_restarts_or_kills_a_unit` | `scripts/cplat/dispatch_watchdog.py:205-210`; the module imports no process control | `os.kill` and `Popen` are patched to fail, and the unit dict stays unchanged. |
| AC-271.6 | met | `::test_the_recommended_preset_sends_the_watchdog_events_to_desktop_and_github[idle,slow,reminder]`, `::test_a_platform_escalation_stays_desktop_only_but_its_reminder_goes_to_github`, `::test_a_platform_repo_escalation_is_desktop_only_at_first_and_its_reminder_reaches_github`, `::test_a_watchdog_item_is_notified_on_desktop_and_as_a_github_issue_once[...]`, `::test_each_watchdog_event_can_be_set_in_notify_yaml[...]` | `scripts/cplat/notify_config.py:21-33`, `scripts/cplat/notify_config.py:61-65` (`PLATFORM_ESCALATION` for `escalation` only), `scripts/cplat/notify.py:173-181` (`events_of`) | With no `notify.yaml`, each event is desktop and GitHub instant. In a platform repo the first escalation creates no GitHub issue, and reminder 1 is created as one. |
| AC-271.7 | met | `::test_the_digest_has_a_watchdog_section_with_each_need_and_the_idle_hours`, `::test_an_open_watchdog_need_shows_as_open_and_an_empty_section_is_left_out` | `scripts/cplat/dispatch_watchdog.py:317-342` (`digest_lines`), `scripts/cplat/dispatch_notify.py:167` | Exact lines with kind, item, start, end and duration, plus `slots idle while work waited: 2.5 h`. Entries that ended before the last digest are left out. An open need shows as `to open`. |
| AC-271.8 | met | `tests/cplat/test_271_policy_status_acceptance.py::test_an_out_of_range_value_fails_with_the_key_named[...]` (20m, 120, 5m, 1.4, abc, unknown key), `::test_a_boolean_slow_factor_is_refused_naming_the_key`, `::test_the_commands_fail_naming_the_key[plan,status]`, `::test_the_defaults_are_two_hours_thirty_minutes_and_factor_two`, `::test_valid_values_at_the_minimum_are_accepted_and_kept`, `::test_plan_shows_the_three_keys_with_their_defaults`, `::test_status_says_nothing_without_open_watchdog_needs`, `::test_status_lists_the_open_watchdog_needs_in_one_line`, `::test_status_json_carries_the_watchdog_rows` | `scripts/cplat/dispatch_policy.py:211-230` (`_watchdog`), `:56,65`; `scripts/cplat/dispatch_view.py:225,344,472`; `scripts/cplat/dispatch_status_text.py:183-184` | Exact error lines; the minimums are accepted. Status prints `watchdog: idle spec-266, slow spec-265.1, reminder #42`, and no line without notices. JSON `watchdog[]` is always present. |
| AC-271.9 | met | `tests/cplat/test_271_watchdog_acceptance.py::test_a_stuck_notice_keeps_its_text_and_channels_and_a_quiet_cycle_sends_nothing`, `::test_the_spec_167_kinds_stay_in_the_dispatcher_lists`; the cycle-level guard: unchanged `tests/cplat/test_167_budget_inbox.py::test_a_budget_need_is_notified_once_and_nothing_else_is_ac_167_12`, `::test_the_unit_that_ends_or_lands_is_no_notification_ac_167_12` (real `start --once` cycles, now with the watchdog wired in) | `scripts/cplat/notify.py:173` (a new branch only for the three new kinds), `scripts/cplat/dispatch_notify.py:25-26` | The stuck title, text and GitHub issue are unchanged and sent once. The traced test checks "start, land, end well" through an empty notify pass only. The unchanged AC-167.12 tests run real cycles with starting and landing units and assert no desktop, post or mail. Together they prove the guard. |

## Non-goals

- No code restarts, kills or reschedules units: `dispatch_watchdog.py` only reads units and writes its `watchdog` state section (AC-271.5 test). ✔
- No separate process: the watchdog runs inside `run_cycle` (`dispatch_cycle.py:446`). ✔
- No new channel: `CHANNELS` is unchanged. ✔
- The slot count is unchanged: `ship_slots` is only read. ✔
- No template-owned layout changes. ✔

## Deviations from the plan

- **The status line sits outside t5's `files`.** It is rendered in `scripts/cplat/dispatch_status_text.py:183-184`, which is in no task's `files`. Acceptable: main (spec 272) split the status text out of `dispatch_view.py`, and t5 was re-planned after the land conflict (commit 64f67384).
- **ADR outside every task's `files`.** `docs/adr/173-dispatcher-watchdog.md` and `docs/adr/README.md` are in no task's `files`. Acceptable: design.md (Decisions) asks the orchestrator to create this ADR.
- **Spec status edits.** `spec.md` changed (status, the recorded user answer, back to building). Acceptable: orchestrator bookkeeping, and no criterion changed.
- **Idle reasons ignore spec 272's `waits_for.text`.** The field now exists in the cycle record (`last_cycle.waiting`), but `_waiting` reads the `queue` rows, which do not carry it (`dispatch_watchdog.py:108-123`, `dispatch_cycle.py:430`). So idle reasons read `not started` or `pace band (...)` instead of the text `status` shows. Acceptable for AC-271.2, which fixes no reason wording, but it departs from the design note "once that field exists". Worth a follow-up.
- **Two different reminder `since` values.** `dispatch_view._watchdog_rows` reports a reminder's `since` as the record's `first`, while `dispatch_watchdog.open_rows` uses the need's `since`. Acceptable: AC-271.8 fixes kinds and items only. Worth aligning.
- All six tasks are `done: true`.

## Contract

Matches `design.md` (policy errors and defaults, need shapes and texts, `defer`, `write_needs(watchdog=)`, kinds tuples, digest format, public JSON rows in `docs/JSON-OUTPUTS.md:92,247-251`), apart from the two points above. ✔

## Test review

No unresolved findings. The earlier findings (fixture 1, contract 1, criterion 1) were resolved by the user-approved correction of six acceptance tests (recorded in `cplat spec test-diff`).

## Mutation check (report only)

18 of 20 mutants of the changed code were caught by the acceptance tests (90 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/dispatch_watchdog.py:28 10 → 11`
- `scripts/cplat/dispatch_watchdog.py:305 GtE → Lt`
