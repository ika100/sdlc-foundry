---
spec_id: 270-ship-units-run-in-parallel-slots
title: Ship units run in parallel slots
status: done
priority: P1
shape: platform
---

# 270 — Ship units run in parallel slots

## Problem

The dispatcher has up to 10 slots (`slots` in `.platform/dispatch.yml`), but it starts only one ship unit per repo at a time: every other ready spec is held with the reason `ship-busy` (`dispatch_ready.ship_busy_unit`, ADR-088: "One ship unit at a time … a ship slot per worktree are a follow-up spec"). Run state has been per worktree since ADR-051, and every merge into `main` already holds the repo merge lock (ADR-089), so the original reasons for the rule are gone. The cost is throughput. On 2026-12-21/22 the platform repo ran 4 slots with 1 in use: in 26 hours, 23 unit runs finished 2 specs, while 4 to 5 approved specs (259, 260, 264, 265, 266) waited as `ship-busy`. A clean ship takes about 2.5 hours, so a queue of five specs takes more than half a day even when no unit stops.

## Stories

As someone running the backlog unattended, I want up to `slots` ship units to build at the same time, so that a queue of approved specs is done in hours rather than days.

As the person who watches the dispatcher, I want parallel units not to break each other (shared files, ports, locks, `main` moving under a unit, the plan budget), so that more slots do not mean more stops.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every repo that runs the dispatcher through `cplat` and the plugins).

## Acceptance criteria

Parallel ship units.

- **AC-270.1** Given a dispatch policy with `ship_slots: N` (an integer from 1 to `slots`) and more than one ready spec, when a cycle runs, then it starts ship units until N of them are not ended or no slot is free, each in its own worktree on its own branch, and holds the next ready spec with `ship-busy` only when N ship units are already running; `cplat dispatch status` shows `ship units: <k> of <N>`.
- **AC-270.2** Given a policy without `ship_slots`, when a cycle runs, then at most 1 ship unit runs per repo, as before, and `ship-busy` keeps its meaning. (guard)
- **AC-270.3** Given two ship units running at once, when each runs its build, verification, test-fast and quality checks, then neither reads or writes the other's run state, worktree, test caches, logs or ports. A run of two units of a fixture repo at once ends with both shipped and with the same results as running them one after the other.

Keeping parallel units apart.

- **AC-270.4** Given a ready spec whose approved plan lists files (`files` of its tasks) that overlap the files of a running ship unit's plan, when a cycle schedules, then it does not start that spec and holds it with the new reason `overlaps (<unit>: <up to 3 paths>)`; a spec without a plan yet, or with no overlap, starts as in AC-270.1. The hold ends when the overlapping unit ends.
- **AC-270.5** Given a ship unit whose land finds that `main` moved since its branch point, when it lands, then it merges `main` into its branch under the repo merge lock and runs the land's checks on the merged head, as ADR-089 already demands; a conflict with a path the land cannot settle goes back to the build (spec 266), never to a hand resolution. (guard)
- **AC-270.6** Given a git lock file (`index.lock` and other `*.lock` files git writes) in one unit's git dir, when another unit runs git, then it is not blocked by it: every unit's git writes touch only its own worktree's git dir and the refs of its own branch, and a fetch of the shared object store does not stop for another unit's ref update for more than 30 seconds. (guard)

Budget and pacing.

- **AC-270.7** Given `budget.mode: plan` and N ship units running, when the plan usage reaches the stop level (`stop_percent`), then the cycle starts no new unit and lets running units finish their current phase, as with one unit; given `budget.mode: cost`, the daily limit counts every running unit's tokens and a unit is started only if the limit minus the running units' estimates still covers its estimate.
- **AC-270.8** Given N ship units running and the plan usage under the stop level, when the pace is above the week target, then the cycle lowers the number of units it starts to keep the pace, down to 1, and `status` names the reason (`ship units: 1 of 3 (pace)`).

Reporting.

- **AC-270.9** Given a week with parallel ship units, when `cplat platform runs report --since 7` runs, then it shows per day the specs shipped, the mean number of ship units running at once, and the hours a ready spec waited as `ship-busy` or `overlaps`.

Remote claims.

- **AC-270.10** Given `ship_slots: N` and a ship item that a remote slot has claimed (spec 265) under a live lease and not yet reported, when a cycle schedules, then that claim counts as one running ship unit against N, as a local ship unit does: the cycle starts at most N minus the running local and claimed ship units, `cplat dispatch status` counts the claim in `ship units: <k> of <N>`, and a ready spec whose plan files overlap the claimed item's plan files is held with `overlaps (<item>: <up to 3 paths>)` as in AC-270.4; once the claim is reported or its lease expires, it no longer counts and its overlap hold ends.

Host load.

- **AC-270.11** Given running units on one machine, when a cycle schedules, then it starts a new unit (ship or fix) only while the host's 5-minute load average is below `max_load` (default: the number of CPU cores) and free memory is above `min_free_memory` (default 4 GiB); otherwise it holds the next ready item with `host busy (load <l> of <max>, <m> GiB free)`, starts nothing, and never stops a running unit. `cplat dispatch status` shows the host line `host: load <l> of <max>, <m> GiB free`.
- **AC-270.12** Given several units running test suites at once, when each starts its tests (`test-fast`, `quality`, `ci`), then the pytest workers of all units together stay within one host budget (default: the number of CPU cores): a run takes `max(1, budget / running test runs)` workers at its start, and a run that waits for its share waits no longer than 10 minutes before it starts with 1 worker. The same test run on an idle host and on a host with 4 units testing ends with the same result, and no unit stops as "hung" while its test log still grows.

## Non-goals

- Ship units on more than one machine (spec 265 covers remote slots; a merge lock across machines stays out of scope).
- Changes to how a fix unit runs or lands.
- Resolving conflicts by hand or by an agent editing conflict markers.
- A central spec-number reservation for parallel spec writing (the dispatcher ships approved specs; it creates none).
- Changing the repo merge lock, its catch-up rounds or its fast lane.

## Assumptions

- **A1** `ship_slots` is a separate policy key, and the default stays 1, so a repo opts in (other option: ship units simply use `slots`; affects AC-270.1, AC-270.2).
- **A2** Overlap is judged on the planned `files` of tasks that are not done, by path and by directory prefix for a task that lists a directory (other option: no overlap check and rely on spec 266's re-plan at land; affects AC-270.4) (decided by the person 2026-12-22: hold).
- **A3** A spec without a plan is not held for overlap; its plan is checked when written, and a later overlap is handled at land by spec 266 (other option: hold a spec without a plan while any ship unit runs; affects AC-270.4).
- **A4** Shared host resources (devbox caches, `uv` cache, Docker images) are read-shared; anything a run writes per run (ports, test caches, logs, pytest base temp) is per worktree (affects AC-270.3).
- **A5** Pacing lowers the number of new units and never stops a running one (other option: pause the newest unit; affects AC-270.8).
- **A6** The platform repo's own `.platform/dispatch.yml` sets `ship_slots: 2` once this ships, and 3 after one week without a stop caused by parallel units (other option: start with 3; affects rollout only) (decided by the person 2026-12-22).
- **A7** Spec 266 (land conflict goes back to the build) and issue #1605 (stale `index.lock` after a killed command) are done first, because parallel units make both cases more frequent (affects AC-270.5, AC-270.6).
- **A8** Spec 265 is built before AC-270.10; a remote claim counts against `ship_slots` and for the overlap hold only while its lease is live, and an expired lease frees the ship slot at once, as it frees the slot in spec 265 (other option: count it until the dispatcher records the `unfinished` end; affects AC-270.10).
- **A9** A remotely claimed item's plan files are those of the plan the dispatcher's machine can read for it: the approved plan, or the plan on the unit's branch as last pushed; a claimed item with no readable plan holds no spec for overlap, as A3 does for a local unit (other option: hold every overlapping-unknown spec while a claim without a plan runs; affects AC-270.10).
- **A10** The load cap and the worker budget come from 2026-12-22: with 4 building and 4 landing units, about 33 pytest processes ran on 12 cores (load about 190), a 31 s test run took 29 minutes, two specs (264, 265) stopped as "hung" while their tests still ran, and memory ran out (#1622). Both limits are on by default, so `ship_slots` can go up safely (other option: rely on the person setting `slots` by hand; affects AC-270.11, AC-270.12) (decided by the person 2026-12-22).
- Decided by the user (2026-12-22, stop of spec-270.1): red-tests unit: acceptance tests written and red (trace 10/10) but uncommitted; stale index.lock in the worktree git dir (.git/worktrees/sdlc-foundry-spec-270/index.lock, held >20 min, see #1605) blocks git add/commit. Remove the lock if no git process runs, commit tests/cplat/test_270_*_acceptance.py, then run the test review and cplat component build reviewed Answer: "The stale lock is removed and the red tests are committed (b16e429a). Main is merged in with the amended, approved spec: AC-270.11 (host load cap) and AC-270.12 (shared test-worker budget) are new. Re-plan for them with the architect, add red tests for both, run the test review, then build. #1605 is fixed on main."
- Decided by the user (2026-12-26, stop of spec-270.2): Mark AC-270.5 and AC-270.6 (guard) in spec.md (they keep existing behaviour, ADR-089 / git lock isolation)? Answer: "Approved by the person on 2026-12-26 and committed on the branch: AC-270.5 and AC-270.6 are marked (guard), like AC-270.2, so their tests may pass at red time. Close the gap the test review named for AC-270.3 (and for AC-270.5 if it still stands), run build reviewed again and go on with the build."
- Decided by the user (2026-12-26, stop of spec-270.3): test_a_ship_busy_hold_becomes_one_wait_record_when_it_ends_ac_270_9 (seen at T0 and T0+5min, hold ends at T0+1h) expects 3600 s, but test_a_gap_of_more_than_15_minutes_closes_the_wait_at_the_last_cycle_that_saw_it_ac_270_9 (seen at T0 and T0+10min, hold gone at T0+2h) expects 600 s, and design.md says now-seen > 15 min closes at seen (which gives 300 s for the first). Both cannot pass with a 15-minute threshold. Which changes? Answer: "Approved by the user on 2026-12-26 and done: the two AC-270.9 tests with gaps of 55 and 30 minutes now have check-ins at most 10 minutes apart, their expected results are unchanged, and the 15-minute rule of the design stays. The approval is recorded with cplat spec test-diff --approve. Go on with the remaining tasks."
- Decided by the user (2026-12-30, stop of spec-270.8): Send https://github.com/ika100/sdlc-foundry/pull/1841 back to the build for another land re-plan? Answer: "Yes, re-plan again (approved by the user, 2026-12-30). The blocker is settled: design.md on the branch now reads remote claims through dispatch_claims, the claim store of spec 265. The setup of the AC-270.10 acceptance test changes through a spec correction; its assertions stay."
- Decided by the user (2026-12-30, stop of spec-270.10): Change remote_claim() in test_270_ship_slots_acceptance.py to write the claim through the dispatch_claims store, tests only, as a spec correction? Answer: "Done and approved by the user (2026-12-30): remote_claim() now writes to the dispatch_claims store (ad274ce9), recorded with spec test-diff --approve; 28 tests of the file passed. t3 and t4 are merged: mark them done and go on with t11 and t12."
- Answered by the Claude session that runs the dispatcher (2026-12-31, stop of spec-270.11): test-fast hangs in verification unit of spec 270 (pid 27311, 27+ min, normally 15 s); needs a look at the stuck process and log
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 1db1baca, 2 commits behind origin/main: fixes merged since are not in this run. Answer: "Nothing hung: the build's own full test run took 27:21 on 180ac288 (21526 passed, 2 failed, see #1903 for the time limit). The 2 failures (test_172_quiet, ac_172_3) are not from this spec: they fail the same way on main under cplat quiet, and pass alone. The dependency map is recorded; the selected tests pass. Go on with verification and landing."

## Notes for the architect

- ADR-088's Consequences ("One ship unit at a time …") need an amendment or a new ADR that names `ship_slots`.
- `dispatch_ready.ship_busy_unit` returns one id; it becomes a count against `ship_slots`. `dispatch_cycle._schedule` and the snapshot in `dispatch_cycle` (spec 193) both apply the rule.
- Known shared things to check for AC-270.3: the port pick of spec 131, the test-fast dependency record (ADR-123), the headless log directory per worktree, `cplat-ship.json` per worktree git dir (ADR-051), and the run store's local buffer.
- A unit that lands holds no build slot already (docs: "A unit that only lands … holds no build slot"); keep that.

## Open questions

None.

## Changelog

- 2026-12-22 created
- 2026-12-22 priority P1 proposed: P1: normal bug or feature
- 2026-12-22 approved
- 2026-12-22 draft: amend: remote ship claims count against ship_slots and the overlap hold
- 2026-12-22 amended: remote ship claims (spec 265) count against ship_slots and the overlap hold (new AC-270.10, A8, A9)
- 2026-12-22 approved
- 2026-12-22 draft: amend: host load cap and shared test-worker budget
- 2026-12-22 amended: host load cap and shared test-worker budget (new AC-270.11, AC-270.12, A10), by the person's decision
- 2026-12-22 approved
- 2026-12-22 answer to the stop of spec-270.1 approved by the user: "The stale lock is removed and the red tests are committed (b16e429a). Main is merged in with the amended, approved spec: AC-270.11 (host load cap) and AC-270.12 (shared test-worker budget) are new. Re-plan for them with the architect, add red tests for both, run the test review, then build. #1605 is fixed on main."
- 2026-12-26 approved by the user: AC-270.5 and AC-270.6 are marked (guard); they describe what the platform already does, so their tests may pass before the build
- 2026-12-26 answer to the stop of spec-270.2 approved by the user: "Approved by the person on 2026-12-26 and committed on the branch: AC-270.5 and AC-270.6 are marked (guard), like AC-270.2, so their tests may pass at red time. Close the gap the test review named for AC-270.3 (and for AC-270.5 if it still stands), run build reviewed again and go on with the build."
- 2026-12-26 answer to the stop of spec-270.3 approved by the user: "Approved by the user on 2026-12-26 and done: the two AC-270.9 tests with gaps of 55 and 30 minutes now have check-ins at most 10 minutes apart, their expected results are unchanged, and the 15-minute rule of the design stays. The approval is recorded with cplat spec test-diff --approve. Go on with the remaining tasks."
- 2026-12-29 building
- 2026-12-29 done
- 2026-12-30 answer to the stop of spec-270.8 approved by the user: "Yes, re-plan again (approved by the user, 2026-12-30). The blocker is settled: design.md on the branch now reads remote claims through dispatch_claims, the claim store of spec 265. The setup of the AC-270.10 acceptance test changes through a spec correction; its assertions stay."
- 2026-12-30 back to building: re-plan after a land conflict (spec 266)
- 2026-12-30 answer to the stop of spec-270.10 approved by the user: "Done and approved by the user (2026-12-30): remote_claim() now writes to the dispatch_claims store (ad274ce9), recorded with spec test-diff --approve; 28 tests of the file passed. t3 and t4 are merged: mark them done and go on with t11 and t12."
- 2026-12-31 answer to the stop of spec-270.11 given by the Claude session that runs the dispatcher: "Nothing hung: the build's own full test run took 27:21 on 180ac288 (21526 passed, 2 failed, see #1903 for the time limit). The 2 failures (test_172_quiet, ac_172_3) are not from this spec: they fail the same way on main under cplat quiet, and pass alone. The dependency map is recorded; the selected tests pass. Go on with verification and landing."
- 2026-12-31 done
