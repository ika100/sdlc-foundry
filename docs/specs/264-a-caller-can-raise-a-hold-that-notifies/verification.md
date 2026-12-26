# Verification — 264 A caller can raise a hold that notifies the owner

**Result:** pass
**Commit:** 383439a0 · **Base:** 107c97fd (spec 264 commits only; the given base 9524cb8f also carries stacked specs 262, 263, 267) · **Trace:** 8/8 criteria named by tests

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-264.1 | met | `tests/cplat/test_264_caller_hold.py::test_a_hold_on_an_issue_exits_0_and_lists_one_hold_need`, `::test_a_hold_on_a_spec_names_the_spec_and_the_clearing_command`, `::test_the_reason_is_stored_exactly_as_given`, `::test_next_json_lists_the_hold_with_object_reason_and_command`, `::test_the_text_output_of_needs_and_next_shows_item_and_reason`, `::test_the_need_stays_until_cleared`, `::test_a_hold_works_in_a_platform_repo_without_a_dispatch_policy` | `scripts/cplat/dispatch_hold.py:92` (need item), `scripts/cplat/needs.py:667`, `:735`, `:792`; `scripts/cplat/nextcmd.py:260`; `scripts/cplat/nextstate.py:71`, `:145`; `scripts/cplat/nextscreen.py` (stopped group, `Held:` line) | exactly one `hold` item in needs and in `waiting.entries`; object, repo, reason as given, clearing command asserted |
| AC-264.2 | met | `tests/cplat/test_264_caller_hold_dispatch.py::test_plan_shows_the_item_as_held_with_the_callers_reason`, `::test_a_spec_hold_is_shown_in_plan_as_held`, `::test_no_unit_starts_for_a_held_item_while_the_hold_stands`, `::test_status_shows_the_held_item_with_the_reason_after_a_cycle`, `::test_a_unit_already_running_when_the_hold_is_raised_is_not_stopped`; `tests/cplat/test_264_ready_unit.py` | `scripts/cplat/dispatch_ready.py:60`, `:313`; `scripts/cplat/dispatch_view.py:288` | plan and status text both asserted as `held: <reason>`; running unit's pid stays alive |
| AC-264.3 | met | `tests/cplat/test_264_caller_hold.py::test_the_command_sends_the_notification_without_a_dispatcher`, `::test_the_title_of_a_spec_hold_names_the_spec`, `::test_hold_follows_the_channels_of_stuck_when_notify_yaml_sets_nothing_for_hold`, `::test_without_a_configured_channel_the_hold_is_recorded_and_the_command_says_nothing_was_sent`, `::test_quiet_hours_hold_the_notification_as_for_the_dispatchers_own_needs`, `::test_a_failing_channel_is_named_the_hold_stays_and_the_exit_is_0`, `::test_the_next_raise_of_the_same_hold_retries_the_failed_channel`, `::test_the_notification_pass_of_the_dispatcher_retries_a_failed_channel` | `scripts/cplat/dispatch_hold.py:63`, `:75`; `scripts/cplat/dispatch_notify.py:105`; `scripts/cplat/notify.py:483`, `:537`; `scripts/cplat/notify_config.py:147` | failed channel stays unsent, so both retry paths resend it |
| AC-264.4 | met | `tests/cplat/test_264_caller_hold.py::test_the_same_hold_again_is_not_sent_again_and_the_need_stays_single`, `::test_the_notification_pass_of_the_dispatcher_does_not_send_a_notified_hold_again`, `::test_a_different_reason_sends_exactly_one_new_notification_and_replaces_the_old_reason`; `tests/cplat/test_264_caller_hold_dispatch.py::test_a_new_reason_replaces_the_old_one_in_plan_and_needs` | `scripts/cplat/dispatch_state.py:274` (same reason keeps `since`), `scripts/cplat/dispatch_hold.py:92` (id = sha of reason + since) | `held:` of the new reason checked in plan |
| AC-264.5 | met | `tests/cplat/test_264_caller_hold.py::test_the_clear_form_removes_the_need_from_needs_and_next_and_sends_nothing`, `::test_clearing_an_item_without_a_caller_hold_exits_0_and_changes_nothing`, `::test_the_same_item_and_reason_after_a_clear_is_notified_again`, `::test_a_pass_after_a_clear_resolves_the_old_hold_and_sends_nothing`; `tests/cplat/test_264_caller_hold_dispatch.py::test_resume_of_the_item_lifts_the_caller_hold_and_the_need`, `::test_the_next_cycle_judges_a_cleared_item_as_before_the_hold`, `::test_clearing_by_resume_or_by_the_clear_form_sends_nothing`, `::test_the_same_hold_after_a_resume_is_notified_again` | `scripts/cplat/dispatch_hold.py:84`; `scripts/cplat/dispatch_state.py:260`, `:287`; `scripts/cplat/dispatch.py:348`, `:429` | |
| AC-264.6 | met | `tests/cplat/test_264_caller_hold.py::test_an_open_hold_is_listed_under_held_in_the_digest`, `::test_the_hold_stays_in_every_digest_while_it_stands`, `::test_a_cleared_hold_is_no_longer_in_the_digest`, `::test_a_caller_hold_is_listed_once_in_the_digest` | `scripts/cplat/dispatch_notify.py:138` | |
| AC-264.7 | met | `tests/cplat/test_264_caller_hold.py::test_a_refused_hold_exits_1_with_one_line_and_leaves_no_trace` (11 cases), `::test_the_error_names_the_problem`, `::test_a_reason_of_500_characters_is_accepted`, `::test_a_directory_that_is_no_platform_repo_is_refused` | `scripts/cplat/dispatch_hold.py:31` (validation runs before any write or send) | exit 1, one `ERROR` line, no state, no send asserted per case |
| AC-264.8 | met | `tests/cplat/test_264_caller_hold.py::test_needs_and_next_json_keep_schema_1_and_validate_against_the_page_with_a_hold`, `::test_a_stuck_item_keeps_its_fields_and_values_next_to_a_hold`, `::test_a_stuck_item_is_still_notified_once_with_its_own_event`, `::test_the_page_documents_the_kind_hold_and_the_new_waiting_entries`, `::test_a_notify_yaml_written_before_this_spec_still_loads_and_keeps_its_routing`; `tests/cplat/test_json_outputs_contract.py` (AC-263.3 check, in the green run) | `docs/JSON-OUTPUTS.md` (kind `hold`, six `waiting.entries` rows); `scripts/cplat/notify_config.py:147`; `tests/cplat/support_json_outputs.py` (fixture reaches a `hold` item) | |

## Non-goals

No event stream, new channel, server, daemon, GitHub label or comment, unit stop, `cplat ui` placement or cross-machine state was added. The code names no particular caller. The dispatcher's own `stuck` path keeps its behaviour: the `notify.process` changes add an outcome map, a file lock and an optional `scope`; without `scope` the pass sends and resolves as before. No template-owned layout was touched. ✔

## Deviations from the plan

- `tests/cplat/test_dispatch_notify.py` is in no task's `files`: its `SYSTEM_KINDS` expectation gains `hold`, as the design requires. Acceptable.
- `docs/adr/169-caller-holds.md` and `docs/adr/README.md` are in no task's `files`: the design asks the orchestrator to create the ADR. Acceptable, but the ADR still has its template placeholders under Context and Consequences. Fill them before the PR.
- Stale wording, outside the criteria: the `docs/dispatch.md` notifications paragraph still says "Elsewhere it sends all six" (seven kinds now), and the `dispatch_notify.py` module docstring still lists six notified kinds. Acceptable, small follow-up.
- All seven tasks are marked `done`. `ux.md` does not exist.

## Contract

The build matches `design.md`: the verb and its flags, the check order and error lines, the raise and clear output lines, `steering.caller_holds`, the need item and its id, `process(scope=…)` outcomes, the `hold` fallback to `stuck`, and the `waiting.entries` rows. ✔

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_264_caller_hold_dispatch.py` | assertions kept | the fixture policy now sets `sources: [issues, specs]`, so spec candidates reach the plan; no test, id or assertion changed | no: issues are still a source, and spec holds are now actually exercised (stricter reach) |

The person-approved change to `tests/cplat/test_264_caller_hold.py` (and to the dispatch file) removed `time.sleep(1.1)` only. The faked clock (`ds.now` / `notify.now`, `dispatch_world._patch_clock`) still advances `since`, so the new-id assertions still test the same thing. Not looser.

## Mutation check (report only)

1 of 20 mutants tested in 91 s (time budget of 90 s, `--budget`); the score covers the tested ones.

1 of 1 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
