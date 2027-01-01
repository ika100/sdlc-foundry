# Verification — 282 Local events tell a waiting session when something finishes

**Result:** pass
**Commit:** 300689cb · **Base:** d321a415 (diff read against merged main `1c3ba493`) · **Trace:** 11/11 criteria named by tests, none missing

Re-verification after the land re-plan (spec 266): t2 (`cplat.py` PLUMBING entry) and t3 (`runs.py` `_end_event`) were rebuilt on main's code and main was merged in. Phase 3 (given): all 282 acceptance tests and `test_runs.py` pass (187 passed), quality green; full ci red only on `test_178_seam.py` timeouts under machine load (passes alone, not touched by this spec). Since the first verification (`8ac00630`) no acceptance test of this spec changed; the only spec-code changes are main's own code in `comprelease.py`, `cplat.py`, `dispatch.py`, `dispatch_cycle.py`, `land_merge.py`, `runs.py`, `ship.py`, `waitdetach.py`, with every 282 hook still in place.

Departure: `BASE_REF` d321a415 is an old main; `d321a415..HEAD` carries 466 files of main's own work, so the spec's own change was read as `1c3ba493..HEAD` (the main commit merged in by `b1a8ca81`), 39 files.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-282.1 | met | `tests/cplat/test_282_events_acceptance.py::test_a_follow_prints_start_and_then_each_new_event_in_order_within_5_seconds_ac_282_1`, `::test_the_real_process_prints_start_and_a_new_event_within_5_seconds_ac_282_1` (real `cplat.py events` process) | `scripts/cplat/eventscmd.py:50-125`, `scripts/cplat/events.py:146-159`, `scripts/cplat/cplat.py:122` (`"events": "eventscmd"`) | `POLL = 2.0` (`events.py:26`) instead of design's 1.0; within the 5 s |
| AC-282.2 | met | `test_282_events_acceptance.py::test_every_event_line_is_one_json_object_..._ac_282_2`; `tests/cplat/test_282_events_page.py` (fields, kinds, outcomes, schema note, release comparison, real lines reach every row) | `events.py:39` `_ORDER`, `events.py:255-285` (ids only); `scripts/cplat/json_outputs.py:32-33` STREAMS/PUBLIC, `:183-184` extra-key check; `docs/JSON-OUTPUTS.md` | |
| AC-282.3 | met | `test_282_events_acceptance.py::test_two_readers_each_get_the_events_after_their_own_position_ac_282_3`, `::test_after_with_follow_...`, `::test_without_after_and_without_follow_all_retained_events_...`; `tests/cplat/test_282_events_dispatch.py::test_followers_that_read_events_disturb_no_other_reader_and_not_wait_ac_282_3` | `events.py:132-159`, `eventscmd.py:75-96` | |
| AC-282.4 | met | `test_282_events_acceptance.py` gap tests (replaced, number above newest, expired, filters, exit 3 with and without follow, lost list new id, running follow replaced within 5 s) | `events.py:156` reason, `events.py:180-196` `_open_list`; `eventscmd.py:92-93`, `:108-118` | |
| AC-282.5 | met | `test_282_events_acceptance.py` AC-282.5 block (kind and repo filters, `--once`, TIMEOUT exit 2, default 540, limits 1/7200, usage errors exit 1 naming allowed values with empty stdout, wait only with `--follow`, `::test_a_follow_of_a_headless_session_outlives_it_and_records_its_result_ac_282_5`) | `eventscmd.py:19-20`, `:55-68`, `:99-124`; `scripts/cplat/waitdetach.py:46,93-94` `_EVENTS` | |
| AC-282.6 | met | `tests/cplat/test_282_events_runs.py::test_a_run_that_ends_writes_one_run_ended_with_its_id_kind_and_outcome_ac_282_6` (4 outcomes), `::test_every_run_that_ends_writes_its_own_event_nested_ones_too_ac_282_6`, `::test_a_run_that_only_waits_writes_no_event_ac_282_6`, `::test_a_run_inside_a_benchmark_writes_no_run_ended_ac_282_6`, `::test_the_event_is_written_after_the_record_left_the_active_file_ac_282_6` | `scripts/cplat/runs.py:797-810` `_end_event`, called at `runs.py:866` after the lock and the active-file unlink | rebuilt on main's `runs.py` |
| AC-282.7 | met | `test_282_events_dispatch.py` AC-282.7 tests (accepted outcome, ready-to-land then done, landing not merged then escalated, lost once, stale/repeated/refused none, no event keys in claim/outcome) | `scripts/cplat/dispatch_report_claim.py:147`; `scripts/cplat/dispatch_remote.py:144` (`lost`), `:256` (`done`), `:268` (`escalated`), `:272-274` `claim_event`, `:299` (stuck) | |
| AC-282.8 | met | `test_282_events_dispatch.py` AC-282.8 tests (nothing running at once, one drain never two, cycle that sees the last unit end, resume none, status/plan without a loop) | `scripts/cplat/dispatch_drain.py:21-40` `settle`; `scripts/cplat/dispatch.py:315,330,386`; `scripts/cplat/dispatch_cycle.py:514-517`; `scripts/cplat/dispatch_state.py:138,245-262` | |
| AC-282.9 | met | `tests/cplat/test_282_events_merges.py`; `tests/cplat/test_282_events_releases.py` (platform done/failed, confirmation stop none, e2e never appears none, component tag wait green/red/timeout, system wait once per component); `test_282_events_runs.py::test_a_benchmark_writes_benchmark_finished_and_no_run_ended_ac_282_9` | `scripts/cplat/land_merge.py:314,321,325`; `scripts/cplat/appship_merge.py:116`; `scripts/cplat/ship.py:2575-2576`; `scripts/cplat/platrelease_publish.py:187-198,221`; `scripts/cplat/comprelease.py:599-604`; `scripts/cplat/sysrelease_wait.py:132-143,177,182`; `runs.py:803-805` | |
| AC-282.10 | met | `test_282_events_runs.py::test_20_processes_writing_50_events_each_leave_1000_consecutive_numbers_ac_282_10` (real processes, seq 1..1003, 1000 distinct refs), `::test_a_run_ends_with_the_same_result_when_its_event_cannot_be_written_ac_282_10`; same-result tests in `test_282_events_dispatch.py`, `test_282_events_merges.py`, `test_282_events_releases.py` | `events.py:165-173` flock, `events.py:255-285` `emit` never raises, one `note: event not written: <cause>` line | |
| AC-282.11 | met | `test_282_events_dispatch.py` AC-282.11 guards (escalation once then idle, other readers hide nothing, red once then idle, timeout exit 2, drain event does not change `wait`) | dispatcher events (`events_add`, `events_unseen`, `mark_seen`) untouched; only the `drain` key added (`dispatch_state.py:138`) | |

## Non-goals

None violated. No daemon, server, webhook or network API; no notification from an event; no carrying between machines (slot-machine events asserted absent); no event for website merges; existing waits not switched to events; #1762 not touched. No template-owned layout change.

## Deviations from the plan

- `docs/adr/182-local-event-list.md`, `docs/adr/README.md`: the ADR design.md asks for, renumbered from 179 (taken); acceptable.
- `docs/backlog.md`: status line `building`; acceptable (generated index).
- `tests/cplat/test_265_documents.py`: AC-265.11's `PUBLIC` assertion adds `STREAMS`, as AC-282.2 extends "exactly the six outputs" like AC-265.11 did; acceptable, `OUTPUTS` still asserted to be six.
- `tests/cplat/support_282.py` and the `test_282_*` files: the acceptance tests and their support, in no task's `files`; acceptable.
- `platrelease_publish._upgrade_e2e` raises `StillRunning` (no event) also for an e2e run that never appears, where design's Writers table lists `absent` under `failed`; acceptable: AC-282.9 excludes a release wait that times out, and `test_a_release_whose_e2e_run_never_appears_in_time_writes_none_ac_282_9` fixes it.
- `land_merge.merge` also writes `pr-merged` when polling finds the PR merged or the squash commit on the base after a failed `gh pr merge`; acceptable, design's Writers table names all three returns.
- `run-ended` outcomes widened to the slot's own words (A12); a claim ending yields two events (claim and its run record, A11); acceptable, both in design.
- Every task has `done: true`; contract otherwise matches `design.md`; no `ux.md`.

## Contract

Matches `design.md` apart from `POLL` (2.0 s, within AC-282.1) and the `absent` e2e case above.

## Suppressions in acceptance tests

none

## Tightened acceptance tests

none

## Deferred test approvals

none (`cplat spec deferred --reviewer`: `DEFERRED: none`)

## Unresolved test-review findings

none

## Mutation check (report only, from the first verification)

9 of 20 mutants tested in 89 s (time budget of 90 s); 8 of 9 caught (89 %; spec 152, report only). Survived: `scripts/cplat/dispatch_drain.py:38 False → True` (the return value of `settle`, which no caller reads).

## Mutation check (report only)

7 of 20 mutants tested in 90 s (time budget of 90 s, `--budget`); the score covers the tested ones.

6 of 7 mutants of the changed code were caught by the acceptance tests (86 %; spec 152, report only).

Survived (a test that names the criterion would fail if it checked this):
- `scripts/cplat/dispatch_drain.py:38 False → True`
