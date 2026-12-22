# Verification — 262 The dispatcher runs unattended without a session

**Result:** pass
**Commit:** d0670b05 · **Base:** d2260a16 · **Trace:** 8/8 criteria named by tests (AC-262.7 only by a comment: it is a human done-condition)

The result covers the criteria a build can meet (AC-262.1–6, AC-262.8). AC-262.7 is a human done-condition in plan.md `human_steps` (real Linux-container run on the release candidate, a `docs/PERFORMANCE.md` row). It cannot exist before the release candidate, so it is marked `open (human step)` and left out of the result. It must be closed before the release.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-262.1 | met | `tests/cplat/test_262_readings.py::test_a_rate_limit_event_gives_one_point_per_window_with_percent_reset_and_time_ac_262_1`, `::test_a_recorded_event_is_a_reading_the_next_plan_uses_ac_262_1`, `::test_an_event_with_one_window_leaves_the_other_windows_last_reading_ac_262_1`, `::test_a_session_run_by_run_once_logs_text_and_records_the_reading_ac_262_1`, `::test_an_agent_call_records_the_reading_and_answers_from_the_result_event_ac_262_1` | `scripts/cplat/usage_headless.py:43`, `scripts/cplat/usage_readings.py:128`, `scripts/cplat/headless_stream.py:20`, `scripts/cplat/headless.py:267`, `scripts/cplat/headless.py:412`, `scripts/cplat/dispatch_agent.py:51` | used = utilization × 100, reset time and event time asserted; next `plan` reads 42 / 31 %; a one-window event leaves the other window byte-identical |
| AC-262.2 | met | `tests/cplat/test_262_plan.py::test_a_headless_reading_is_named_in_the_json_and_the_line_ac_262_2`, `::test_a_status_line_reading_is_named_in_the_json_and_the_line_ac_262_2`, `::test_given_readings_of_both_origins_the_newest_one_is_used_ac_262_2`, `::test_a_headless_reading_older_than_30_minutes_is_estimated_as_in_ac_210_7_ac_262_2`, `::test_a_usage_limit_message_holds_starts_and_has_no_origin_ac_262_2`, `::test_the_keys_and_source_values_of_ac_210_2_keep_their_meaning_ac_262_2` | `scripts/cplat/dispatch_pace.py:146`, `scripts/cplat/dispatch_pace.py:187`, `scripts/cplat/dispatch_pace.py:201`, `scripts/cplat/dispatch_view.py:242` | origin is an extra key; `source` values unchanged; status JSON `plan` equals plan JSON |
| AC-262.3 | met | `tests/cplat/test_262_readings.py::test_a_stream_without_a_usable_event_ends_as_without_the_spec_ac_262_3[no-event,out-of-range,malformed]`, `::test_a_run_whose_output_has_no_event_logs_it_unchanged_and_records_nothing_ac_262_3`, `::test_a_useless_event_writes_nothing_prints_nothing_and_raises_nothing_ac_262_1_ac_262_3`, `::test_an_unwritable_readings_file_is_no_error_ac_262_1_ac_262_3`, `::test_an_agent_call_without_a_result_line_falls_back_to_one_json_document_ac_262_3` | `scripts/cplat/usage_headless.py:65`, `scripts/cplat/headless_stream.py:31`, `scripts/cplat/usage_readings.py:156` | rc 0, no `readings.json`, empty stdout/stderr asserted |
| AC-262.4 | met | `tests/cplat/test_262_doctor.py::test_a_ready_machine_prints_exactly_five_ok_rows_and_exits_0_ac_262_4`, `::test_a_failing_row_has_one_fix_line_and_the_exit_is_not_0_ac_262_4`, `::test_no_credential_value_is_ever_printed_ac_262_4`, `::test_the_check_makes_no_model_call_and_changes_nothing_but_its_write_test_ac_262_4`, `::test_doctor_without_the_flag_prints_the_rows_it_printed_before_ac_262_4` | `scripts/cplat/doctor.py:1294`, `scripts/cplat/unattended.py:156` | |
| AC-262.5 | met | `tests/cplat/test_262_doctor.py` AC-262.5 tests (claude, github token / GITHUB_TOKEN / App env / stored App, state dir file + read-only, notification desktop-only / github / slack webhook / email fields, budget missing / invalid / plan without OAuth) | `scripts/cplat/unattended.py:27`, `:64`, `:96`, `:110`, `:142` | |
| AC-262.6 | met | `tests/cplat/test_262_start.py::test_a_missing_claude_credential_exits_1_naming_the_variable_and_starts_nothing_ac_262_6`, `::test_a_missing_github_credential_exits_1_naming_the_variable_ac_262_6`, `::test_with_credentials_only_from_the_environment_a_unit_is_carried_to_a_merged_pr_without_input_ac_262_6`, `::test_the_needs_of_the_dispatcher_go_to_the_configured_channel_not_the_desktop_ac_262_6` | `scripts/cplat/dispatch.py:510`, `scripts/cplat/unattended.py:191` | `input()` refused; merged event with green asserted; slack post, no desktop |
| AC-262.7 | open (human step) | none (comment at `tests/cplat/test_262_start.py:147`) | `docs/PERFORMANCE.md` (no row yet) | human done-condition (plan `human_steps`): the real Linux-container run on the release candidate; not judged by this build review |
| AC-262.8 | met | `tests/cplat/test_262_plan.py::test_with_no_reading_one_unit_is_ready_and_the_others_wait_for_the_first_reading_ac_262_8`, `::test_with_no_reading_a_cycle_starts_one_unit_and_never_a_second_ac_262_8`, `::test_as_soon_as_a_first_reading_exists_the_next_cycle_paces_by_it_ac_262_8`, `::test_a_stale_reading_without_a_calibration_keeps_the_starts_held_ac_262_8` | `scripts/cplat/dispatch_gate.py:32`, `scripts/cplat/dispatch_pace.py:168`, `scripts/cplat/dispatch_cycle.py:180`, `scripts/cplat/dispatch_view.py:257`, `scripts/cplat/dispatch_view.py:204` | previous TEST LOOSER fixed: `test_262_plan.py:136-137` now assert the literal line `plan usage unknown: 1 unit until the first reading` (`support_262.py:17`) in the text of both `plan` and `status` |

## Non-goals

No change to `usage_sensor.py` (AC-210.5), no daemon, server or web UI, no machine/container checks in the unattended rows, no event stream, no new `source` values, no CI job needing a subscription. No template-owned layout changes. ✔

## Deviations from the plan

- `docs/adr/163-headless-sessions-stream-json.md`, `docs/adr/README.md`: in no task's `files`; the ADR is required by design.md Decisions. Acceptable.
- `tests/cplat/test_262_{readings,plan,doctor,start}.py`, `tests/cplat/support_262.py`: acceptance tests outside task `files`. Acceptable.
- `scripts/cplat/dispatch_view.py:204-209`: `status_doc` calls `dispatch_cycle.evaluate` in first-reading mode to list the waiting candidates before any cycle. In design.md, `status` reads `last_cycle.held`. `evaluate` reads GitHub and may make the cached premise/mode agent calls, so `status` can now cost model calls. Acceptable only because this happens only in first-reading mode, which ends with the first unit's reading. A follow-up should restrict it to reading state.
- `scripts/cplat/headless_stream.py:23`: a broken line beginning with `{"type"` is dropped. The design table says such a non-object line is written unchanged. Acceptable: it keeps raw stream junk out of the log, and the `malformed` case asserts it.
- `usage_readings.record_points` returns `bool`, the contract says `None`. Acceptable (callers use it, never raises).
- Every task has `done: true`; AC-262.7 stays open as the plan's human step.

## Contract

Matches design.md apart from the deviations above. Plan JSON adds `origin` and `first_reading`; doctor `--unattended` text and JSON formats as specified; `start` error text as specified.

## Tightened acceptance tests

| File | Reason | Asserts the criterion as written |
|---|---|---|
| `tests/cplat/test_210_pace.py` | type-only change the type check needs (diff also carries the planned t3 rewrites: `(status line)` suffix, no-reading test rewritten to AC-262.8) | yes: the rewritten test asserts one unit starts and no budget need, as AC-262.8 states |
| `tests/cplat/test_262_plan.py` | AC-262.8: the status text now asserts the first-reading line (commit d0670b05, line 137) | yes: the literal line is asserted in both `plan` and `status` text, as the criterion states |

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_262_readings.py` | assertions kept | an int was added to a datetime (TypeError before any code ran); now `dt.timedelta` | no: same assertions, the fixture (reading 10 min old, resets in the future) still reaches the one-window merge |

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
