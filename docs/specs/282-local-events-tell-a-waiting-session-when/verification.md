# Verification — spec 282

**Result:** pass

Base `4e70c508`..HEAD. Phase 3 (given): `devbox run ci` green, test-fast 1677 passed, load repeat x3 green. Edited no code or tests.

## Criteria

| AC | Verdict | Test | Code |
|---|---|---|---|
| 282.1 | met | test_282_events_acceptance.py::test_a_follow_prints_start_and_then_each_new_event_in_order_within_5_seconds_ac_282_1, ::test_the_real_process_prints_start_and_a_new_event_within_5_seconds_ac_282_1 | eventscmd.py:50-125 (start line, POLL 2 s, `events.py:26,146-154`) |
| 282.2 | met | test_282_events_acceptance.py::test_every_event_line_is_one_json_object_..._ac_282_2; test_282_events_page.py (page fields, kinds, schema note, release comparison, real lines reach every row) | events.py:39 `_ORDER`, 255-273 (ids only, no text); json_outputs.py STREAMS + extra-key check; JSON-OUTPUTS.md "cplat events" |
| 282.3 | met | acceptance::test_two_readers_each_get_the_events_after_their_own_position_ac_282_3, ::test_after_with_follow_..., ::test_without_after_and_without_follow_all_retained_events_...; dispatch::test_followers_that_read_events_disturb_no_other_reader_and_not_wait_ac_282_3 | events.py:146-159, eventscmd.py:90-96 |
| 282.4 | met | acceptance gap tests (replaced, number above newest, expired, filters, exit 3 with and without follow, lost list gets new id, running follow whose list is replaced within 5 s) | events.py:156 reason, 180-195 `_open_list`; eventscmd.py:92-93, 111-118 |
| 282.5 | met | acceptance::test_a_follow_with_kind_filters..., repo filter, once, TIMEOUT exit 2, default 540, usage errors exit 1 with allowed values and empty stdout, limits 1/7200, wait command only with `--follow`, headless outlives its session | eventscmd.py:55-68, 99-124; waitdetach.py `_EVENTS` |
| 282.6 | met | test_282_events_runs.py::test_a_run_that_ends_writes_one_run_ended_... (4 outcomes), nested runs, wait/pr-wait none, benchmark none | runs.py `_end_event`, called after the record left the active file |
| 282.7 | met | dispatch::test_an_accepted_outcome_writes_one_run_ended_..., ready_to_land then done, landing not merged then escalated, lost once, stale/repeated/refused none, no event keys in claim/outcome | dispatch_report_claim.py:147 (after the refuse, already-reported and stale returns); dispatch_remote.py `claim_event` at `_lost`, `_landed`, stuck |
| 282.8 | met | dispatch::test_a_drain_with_nothing_running_writes_drained_at_once, one drain never two, cycle that sees the last unit end, resume writes none, no loop: status/plan write it | dispatch_drain.py `settle` (flip under state lock, then emit); called from dispatch.py pause/plan/status and dispatch_cycle.py; dispatch_state.py drain record |
| 282.9 | met | test_282_events_merges.py (all merge entries, already-merged none, refused none, gitops merges); test_282_events_releases.py (platform release done/failed, confirmation stop none, e2e never appears none, component tag wait done/red/timeout none, system wait once per component); runs::test_a_benchmark_writes_benchmark_finished... | events.merged in land_merge/appship_merge/ship; platrelease_publish.py `continue_from`/`StillRunning`; comprelease.py wait; sysrelease_wait.py `_write_events`; runs.py `_end_event` |
| 282.10 | met | runs::test_20_processes_writing_50_events_each_leave_1000_consecutive_numbers_ac_282_10 (real processes, asserts seq 1..1003, none twice); `..._ends_the_same_when_its_event_cannot_be_written_...` for run, drain, report, lost, landing, merge, release, system wait | events.py `_locked` flock, `emit` never raises, one `note: event not written: <cause>` line |
| 282.11 | met | dispatch::test_wait_reports_an_escalation_once_and_then_idle, other readers do not hide an event, red once then idle, timeout exit 2 and unit line, drain event does not change `wait` | dispatcher's own events untouched; only a `drain` key added to state (dispatch_state.py:138) |

## Non-goals

None violated. No daemon, server or webhook; no notification path from events; no cross-machine carrying (slot-machine events are asserted absent); `cplat dispatch wait` not changed; #1762 not touched. No layout changes outside the spec.

## Plan and test-diff review

- test_282_events_dispatch.py: one assertion became stronger (`s.retained() == []` instead of the dispatch-kind filter). Three AC-282.10 tests and two AC-282.11 guards were added. The pending correction (two notes: the claim's event and its run record's `run-ended`, design A11) matches A11 and is not weaker. No TEST LOOSER.
- test_282_events_runs.py: the same-result assertion adjusts only the buffered-record count (`1` to `2` records) and keeps the full-string comparison. Every test, id and assertion is kept. No TEST LOOSER.
- Deviations, all acceptable: ADR renumbered 179 to 182 (179 taken); a claim ending writes two events (the claim's and the dispatcher-side run record's, A11), so AC-282.10 sees two notes; `land_merge` also writes `pr-merged` when polling finds the pull request MERGED after a failed `gh pr merge`, since `cplat` was the merger and tests cover the case; the outcome set of `run-ended` is widened to the slot's own words (A12).

## Suppressions in acceptance tests

none

## Tightened acceptance tests

none

## Deferred test approvals

none

## Unresolved test-review findings

none

## Mutation check (report only)

9 of 20 mutants tested in 89 s (time budget of 90 s, `--budget`); the score covers the tested ones.

8 of 9 mutants of the changed code were caught by the acceptance tests (89 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/dispatch_drain.py:38 False → True`
