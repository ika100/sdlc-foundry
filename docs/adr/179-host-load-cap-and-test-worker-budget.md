# ADR-179: Host load cap and test worker budget

**Status:** Proposed (2026-12-29)

## Context

On 2026-12-22 the dispatcher and its units ran 33 pytest processes on a machine with 12 cores. The load average reached about 190,
and two specs were stopped as hung although their tests were only slow (#1622, A10). Each test run sized its own pytest-xdist
workers with a floor of 4 (#1633), so four runs took 16 or more workers on 12 cores. The dispatcher started further units without
looking at the machine, and `slots` was the only brake, set by hand. Both limits outlive spec 270 and apply to every repo on a
machine.

## Decision

The dispatcher starts no unit while the host's 5-minute load or free memory passes its limit, and all test runs on a machine share one pytest worker budget

- **Policy keys.** `host.max_load` is a number > 0 or null (default: the CPU cores of the machine). `host.min_free_memory` is a
  number of GiB >= 0 (default 4); `0` turns the memory check off. Free memory means available memory (`MemAvailable` on Linux, free
  plus inactive plus speculative pages on macOS); where it cannot be read it never holds a start.
- **`host busy` hold.** When the 5-minute load reaches `host.max_load`, or the free memory is below `host.min_free_memory`, the
  candidate that would start is held `host busy (load 14.2 of 12, 3.1 GiB free)`. The check runs once per scheduling pass and before
  any agent call, so a busy host costs no tokens. It holds ship, fix and filler starts alike; running units are never touched.
  `cplat dispatch status` shows a `host:` line and, in JSON, a `host` object.
- **Worker budget.** All `test-fast`, `quality` and `ci` runs of a machine share the registry of live runs that `quiet_limit`
  keeps per user. The budget is `$CPLAT_TEST_WORKER_BUDGET` (an integer >= 1) or else the number of CPU cores. A new run takes
  `max(1, budget // live runs)` workers when that many are free, and otherwise waits. The floor of 4 workers goes.
- **10-minute wait.** A run that finds no free share polls every 5 s and starts with 1 worker after 10 minutes at the latest.
  The wait comes before the run's own deadline.
- **Growth-aware hung watch.** A run is "hung" only when its test is past its time and its test log and progress file have not
  grown for that same time. A slow test on a busy machine that still writes output is left alone.

## Rejected option

Relying on the person setting `slots` by hand. A10 shows the failure: `slots` counts units, not the processes each unit starts,
and nobody adjusts it when other work runs on the machine.

## Consequences

- A start can wait on a busy machine while running units continue; the queue is served when the load falls.
- A test run can wait up to 10 minutes for its share before it starts, with 1 worker at worst.
- Tests run slower when several runs share the machine, but the machine stays usable and fewer runs are stopped as hung.
- A later change must keep the host check before the agent calls and the worker claim before the run's deadline.
