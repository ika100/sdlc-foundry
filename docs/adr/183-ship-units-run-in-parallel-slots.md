# ADR-183: Ship units run in parallel slots

**Status:** Proposed (2026-12-29)

## Context

The dispatcher has up to 10 slots but starts one ship unit per repo at a time; every other ready spec is held as `ship-busy`
(ADR-088). Run state is per worktree (ADR-051) and every merge holds the repo merge lock (ADR-089), so the reasons for the rule
are gone. On 2026-12-21/22 the platform repo ran 4 slots with 1 in use: in 26 hours, 23 unit runs finished 2 specs, while 4 to 5
approved specs waited as `ship-busy` (spec 270).

## Decision

Up to ship_slots ship units run at once per repo; a ready spec whose plan files overlap a running ship unit's (or a live remote claim's) waits as overlaps

- The policy key `ship_slots` (integer 1 to `slots`, default 1) sets how many ship units run at once; `ship-busy` holds a spec only
  when that many already run.
- A ready spec is held with `overlaps (<unit>: <paths>)` when the not-done files of its approved plan overlap those of a running
  ship unit's plan. The hold ends when that unit ends. A spec without a plan yet starts.
- A remote claim counts like a running unit while its lease lives (the `state.json["claims"]` record that spec 265 writes).

### Rejected option

No overlap check, relying on the re-plan at land (spec 266). Two units would build the same files and one would redo its work at
land, which costs more than a wait.

## Consequences

- Throughput: a queue of approved specs runs in parallel instead of one after another.
- Landing ship units hold a ship slot but no build slot.
- Pace and the cost reservation lower new ship starts only; units that run continue.
- Amends [ADR-088](088-a-dispatcher-schedules-orchestrator-runs-from-a-policy-file.md): one ship unit at a time is now the default, not the rule.
