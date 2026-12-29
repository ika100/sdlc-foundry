# Verification — 271 The dispatcher raises idle, slow and unanswered needs

**Result:** pass
**Commit:** 756ee9c1 · **Base:** 7a17e252 · **Trace:** 9/9 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-271.1 | met | `tests/cplat/test_271_watchdog_acceptance.py::test_a_need_open_for_two_hours_is_reminded_with_the_exact_text`, `::test_at_most_three_reminders_per_need_every_remind_after`, `::test_no_reminder_in_quiet_hours_and_one_after_the_window`, `::test_an_answered_resumed_or_skipped_need_loses_its_reminders`, `::test_the_notify_pass_reminds_a_stuck_need_on_both_channels_and_never_twice` | `scripts/cplat/dispatch_watchdog.py:249` (`reminders`), `:279` (text), `scripts/cplat/dispatch_notify.py:105` (`notify_pass` adds reminders) | exact text `reminder 1: 265-some-spec waits for you since 2026-12-21 04:05 (2.1 h)`, not before 2 h, ids 1,2,3,3,3 (cap 3), quiet window delays, gone need drops its record; desktop and GitHub once each |
| AC-271.2 | met | `::test_idle_is_raised_after_30_minutes_of_cycles_and_not_before`, `::test_a_start_resets_the_idle_span`, `::test_a_ship_row_without_ship_room_does_not_count_and_ship_slots_widens_it`, `::test_a_ship_busy_item_counts_as_waiting_and_its_reason_is_named`, `::test_each_cycle_runs_the_watchdog_and_notifies_its_need_once`, `::test_idle_slow_and_reminder_wait_for_the_end_of_quiet_hours` | `scripts/cplat/dispatch_watchdog.py:142` (`_check_idle`), `:126` (need text), `scripts/cplat/dispatch_cycle.py:407-414` | exact text `idle: 1 of 4 slots used for 30 min while 1 items wait (spec-266: not started)`; none at 29 min; `ship_slots` honoured; cycle notifies once over two cycles |
| AC-271.3 | met | `::test_an_open_idle_need_is_closed_and_logged` (empty queue, start, pause), `::test_a_hold_is_not_idle_and_raises_no_need` (budget, paused, drain, usage unknown) | `scripts/cplat/dispatch_watchdog.py:151-164` | any gate hold (`why_not` set, which covers budget and plan stop level) ends the span; closed need goes to `log` and `spans` |
| AC-271.4 | met | `::test_a_unit_over_twice_the_median_is_slow`, `::test_the_baseline_is_the_last_ten_done_units_of_the_same_kind_and_mode`, `::test_slow_factor_comes_from_the_policy`, `::test_fewer_than_three_finished_units_use_the_five_hour_fallback`, `::test_a_slow_need_is_raised_once_per_unit_run`, `::test_a_watchdog_item_is_notified_on_desktop_and_as_a_github_issue_once[slow]` | `scripts/cplat/dispatch_watchdog.py:173` (`_median`), `:187` (text), `:203` (`_check_slow`) | 1.9 h no / 2.1 h yes at median 1.0; last 10 done of same kind+mode; 5 h fallback text `(usual unknown)` |
| AC-271.5 | met | `::test_a_slow_need_closes_when_its_unit_ends` (done, escalated, stuck, gone), `::test_the_watchdog_never_stops_restarts_or_kills_a_unit` | `scripts/cplat/dispatch_watchdog.py:205-210`; module imports no process control | `os.kill`/`Popen` patched to fail; unit dict unchanged |
| AC-271.6 | met | `::test_the_recommended_preset_sends_the_watchdog_events_to_desktop_and_github`, `::test_a_platform_escalation_stays_desktop_only_but_its_reminder_goes_to_github`, `::test_a_platform_repo_escalation_is_desktop_only_at_first_and_its_reminder_reaches_github`, `::test_each_watchdog_event_can_be_set_in_notify_yaml` | `scripts/cplat/notify_config.py:22,31-33`, `scripts/cplat/notify.py:173` (`events_of`) | no `notify.yaml`: desktop+github instant; platform first escalation no GitHub issue, reminder 1 is created on GitHub |
| AC-271.7 | met | `::test_the_digest_has_a_watchdog_section_with_each_need_and_the_idle_hours`, `::test_an_open_watchdog_need_shows_as_open_and_an_empty_section_is_left_out` | `scripts/cplat/dispatch_watchdog.py:317` (`digest_lines`), `scripts/cplat/dispatch_notify.py:168` | exact lines with kind, item, start, end, duration and `slots idle while work waited: 2.5 h`; entries before `last` left out |
| AC-271.8 | met | `tests/cplat/test_271_policy_status_acceptance.py::test_an_out_of_range_value_fails_with_the_key_named` (20m, 120, 5m, 1.4, abc, unknown key), `::test_a_boolean_slow_factor_is_refused_naming_the_key`, `::test_the_commands_fail_naming_the_key`, `::test_status_lists_the_open_watchdog_needs_in_one_line`, `::test_status_json_carries_the_watchdog_rows` | `scripts/cplat/dispatch_policy.py:211` (`_watchdog`), `scripts/cplat/dispatch_view.py:221,397` | exact error lines; `watchdog: idle spec-266, slow spec-265.1, reminder #42`; no line without notices |
| AC-271.9 | met | `tests/cplat/test_271_watchdog_acceptance.py::test_a_stuck_notice_keeps_its_text_and_channels_and_a_quiet_cycle_sends_nothing`, `::test_the_spec_167_kinds_stay_in_the_dispatcher_lists`; existing `tests/cplat/test_dispatch_notify.py` unchanged except the kinds tuple | `scripts/cplat/notify.py:173` (new branch only for the three new kinds), `scripts/cplat/dispatch_notify.py:25-26` | stuck title/text and GitHub issue unchanged and sent once; empty inbox sends nothing |

## Non-goals

No code restarts, kills or reschedules units (`dispatch_watchdog.py` only reads units and writes its state section; AC-271.5 test). No separate process: the watchdog runs inside `run_cycle` (`dispatch_cycle.py:409`). No new channel (`CHANNELS` unchanged). Slot counts are not changed; `ship_slots` is only read. No template-owned layout changes. ✔

## Deviations from the plan

- `docs/adr/173-dispatcher-watchdog.md` and `docs/adr/README.md` are in no task's `files`; acceptable: design.md (Decisions) asks the orchestrator to create this ADR.
- `docs/specs/271-*/spec.md` changed (status `building`, recorded user answer); acceptable: orchestrator bookkeeping, no criterion changed.
- `dispatch_view._watchdog_rows` reports a reminder's `since` as the record's `first` (time first seen), while `dispatch_watchdog.open_rows` uses the need's `since`; the two row builders are not checked to agree (t4 note). Acceptable: AC-271.8 asserts kinds and items only, and the field is documented as "since when the notice is open"; worth aligning later.
- All six tasks are `done: true`. Contract otherwise matches design.md (policy errors, need shapes, `defer`, `write_needs(watchdog=)`, kinds tuples, JSON rows).

## Contract

Matches `design.md`, apart from the reminder `since` noted above. ✔

## Test review

The three test-review findings were resolved by the user-approved test correction of 2026-12-29 (tests only); none unresolved.

## Mutation check (report only)

18 of 20 mutants of the changed code were caught by the acceptance tests (90 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/dispatch_watchdog.py:28 10 → 11`
- `scripts/cplat/dispatch_watchdog.py:305 GtE → Lt`
