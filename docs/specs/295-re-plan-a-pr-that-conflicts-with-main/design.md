# Design — 295 Re-plan a PR that conflicts with main automatically

## Decisions

- **One flag says "this is a ship's land": `land_merge.Mode.ship`.** `for_spec` (called only by ship lands) sets it; `CATCH_UP`, `RELEASE` and `REMOTE` leave it off. Everything ship-only in `land_merge` keys on it, so `cplat pr wait --merge` outside a ship, a remote claim's land and the one-session catch-up (plain `CATCH_UP`) keep today's stop word for word (AC-295.7).
- **The trial merge of AC-295.2 already exists: `land_merge.regenerate`.** When `gh pr update-branch` is refused, `settle` calls `regenerate`, which merges `origin/<base>` locally and raises `Unresolvable(paths=…)` for paths no resolution settles; `ship land` already turns that into `back to build:`. What still stops without paths are `regenerate`'s preconditions. In ship mode two of them are settled instead of stopping (unpushed local commits are carried by the push, a local branch that already contains the base is pushed), and every remaining stop is worded without "rebase is a human decision".
- **The dispatcher's land of a ship unit reuses `land_replan.back_to_build`**, the same function `ship land` uses, so the state, the count of AC-266.5 and the summary line are identical (AC-295.1). The unit then restarts (not counted as a restart) and its headless session runs the land re-plan in code first (`supervisor.land_replan_first`, #1651).
- **Departs from note "Today the dispatcher's land (`land_pr`) catches `merge_lock.Conflict` ... AC-295.1 routes it through the same `back_to_build` as `ship land`":** today no code path hands a *local* ship unit to `cplat dispatch land` (`docs/dispatch.md`: "ship units land themselves"; `land_pr` lands fix units and remote claims). The design still makes `cplat dispatch land <unit>` route a ship unit as AC-295.1 says, because the criterion names that path; the self-landing ship unit's conflicts are covered by AC-266.1 and AC-295.2 to AC-295.4. The "merge-failed" stops of the retro most likely came from the pathless `CONFLICT_HINT` (`cplat component ship escalate 'merge failed'`), which AC-295.2 removes.
- **The re-plan start fixes what it can, then stops through one door.** `land_replan.start` checks out the ship's branch, merges a diverged remote branch (no force, no rebase) and sets uncommitted tracked changes aside on a local ref; every remaining precondition failure raises `CannotStart`, and `land_replan.begin` turns it into `_stop("the land re-plan could not start: <condition>")` (phase `land`, `land_replan.state: stopped`, cause `decision`). That is exactly what `dispatch_answer._land_conflict` / `reopen_stop` already recognise, so the answer path of AC-295.5 needs no change.
- **Set-aside uses plumbing, never `git stash`** (CLAUDE.md: the stash is shared across worktrees). A temporary index copied from the real one, `git add -u`, `write-tree`, `commit-tree -p HEAD`, `update-ref refs/cplat/set-aside/<spec-number>-<UTC stamp>`, then `reset --hard HEAD`. `refs/cplat/*` is never pushed by a branch push, so the PR does not get the changes (AC-295.4).
- **Departs from note "AC-295.6 may already hold ... mark it `(guard)`":** it does not hold. `land_replan.start` reopens tasks only in the working tree's plan.md; `units.prepare` reads the *committed* plan, so the task units stay done and the next open unit is `verification` or `land`, neither of which runs build 2.4a (the architect). A new unit `replan` closes this gap for reopened and unassigned paths alike.
- **ADR:** none new. ADR-166 gets one Consequences bullet (the dispatcher's land of a ship unit and the catch-up refusal follow its decision), as the spec's note suggests. Spec 266 gets a Changelog line naming AC-295.1 (A5).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/land_merge.py` | `Mode.ship`; `for_spec` sets it; `regenerate(..., mode)` settles ahead / already-contains in ship mode; ship-mode wording of `_human` and the regeneration-round stop | changed |
| `scripts/cplat/ship.py` | passes the ship mode everywhere it lands; `CONFLICT_HINT` reworded | changed |
| `scripts/cplat/dispatch_units.py` | `land()` / `land_pr(..., ship_unit=)`: a ship unit's conflict goes back to the build; `landed: back-to-build`; `_observe_land` → `restart-build`; `advance` restarts the unit uncounted | changed |
| `scripts/cplat/land_replan.py` | `start`: checkout, diverged merge, set-aside; `CannotStart`; `begin()`; `commit_land` records `assigned` | changed |
| `scripts/cplat/supervisor.py` | `land_replan_first` calls `land_replan.begin`; runs the `replan` unit when the land re-plan waits for the architect | changed |
| `scripts/cplat/units.py` | unit `replan`: derived, its instruction, its checkpoint | changed |
| `scripts/cplat/runs_built.py` | the "How this was built" line for an assigned path | changed |
| `plugins/component/references/unit-mode.md` | one row for `replan` | changed |

## Contract

### AC-295.1 — `cplat dispatch land <unit>` for a ship unit

Applies when the unit file has `kind: ship` (a local slot: `dispatch_remote` keeps calling `land_pr` without `ship_unit`, so remote claims are unchanged, A1).

```
land_pr(cwd, slug, pr, *, ship_unit: bool = False) -> (landed, summary, cause, evidence)
```

With `ship_unit=True`: `prmod.wait(..., mode=land_merge.for_spec(cwd, state["spec"]))`, and

| caught | unit file | ship state |
|---|---|---|
| `ship.one_session(cwd, st)` true and any `merge_lock.Conflict` | `landed: merge-failed`, summary `conflict with main: a person resolves it (a one-session build is not re-planned)` | escalated `decision` (AC-292.11, unchanged) |
| `land_merge.SpecDiffers` | `landed: merge-failed`, summary = its message | escalated `decision` |
| `Unresolvable` with `paths`, `land_replan.count == 0` | `landed: back-to-build`, `landed_summary: back to build: <PR> conflicts with main in <p1, p2>; re-plan of the tasks that touch them` | `phase: build`, `land_replan: {count: 0, state: pending, pr, paths}`; not escalated |
| same, `count >= 1` (`LandStop`) | `landed: merge-failed`, summary = the AC-266.5 reason | escalated `decision` (AC-266.5) |
| `Unresolvable`/`Conflict` without paths | `landed: merge-failed`, summary = its message (ship-mode wording, never "rebase is a human decision") | unchanged |

Exit of `cplat dispatch land`: 0 merged, 3 back-to-build, 1 otherwise. `_observe_land`: `landed == "back-to-build"` → `Obs("restart-build", reason=summary)`. `advance` on `restart-build`: clear `landed*`, `land_pid`, set `status: running`, `restart(..., count=False)`, print `<unit> back to build: <PR> conflicts with main in <paths>; re-plan of the tasks that touch them`. No `needs-decision` label, no hold, no escalation event.

### AC-295.2 — a refused catch-up in a ship's land

`regenerate(repo, url, watch, rounds, run, mode: Mode)` (replaces the `own_spec` argument; `mode.own_spec` carries it). With `mode.ship`:

- local commits ahead of `origin/<head>`: not a stop; the merge is made on top of them and the push (no force) carries them.
- the local branch already contains `origin/<base>`: push it (no force), wait for the head (`await_head`), line `pushed <n> local commit(s) of <head> that already contain <base>`; no merge.
- conflicting paths after the trial merge: `Unresolvable(paths=…)` as today → `ship land` / `dispatch land` go back to the build.
- clean trial: merge committed (`-s`), pushed without force, `settle` goes on (today's behaviour).
- any other precondition (another branch, uncommitted changes, branch unreadable, wrong repository, `git merge` failed, more than `MAX_REGEN_ROUNDS`): `Unresolvable` without paths, message `<url> could not be brought up to <base>: <why>`.

`ship.CONFLICT_HINT` becomes `the land could not bring the branch up to main; cplat component ship escalate 'merge failed'`. Without `mode.ship` every message is unchanged (`pr.py` still adds `a conflict with main is a human decision`).

### AC-295.3 to AC-295.5 — `land_replan.start` / `begin`

```
class CannotStart(PlatformError)            # the failed condition is the message
def begin(repo, spec_ref) -> tuple[int, list[str]]   # start(); CannotStart or PlatformError → (4, [_stop(...)])
```

Order inside `start`, before anything else it does today:

1. Ship state missing, or not this spec with a pending land re-plan → `CannotStart("<id> has no pending land re-plan")`.
2. Uncommitted changes to tracked files → set aside (below), print `SET ASIDE <n> changed files to refs/cplat/set-aside/<number>-<YYYYMMDDTHHMMSSZ>`.
3. On another branch → `git checkout <st.branch>`; a failed checkout → `CannotStart("this checkout is on <b>, and <st.branch> could not be checked out: <git's last line>")`.
4. `fetch`; diverged from `origin/<branch>` → `git merge --no-ff --no-commit origin/<branch>`; clean → `commit -s --no-edit`; conflict → `merge --abort`, `CannotStart("<branch> and origin/<branch> have diverged; merging them conflicts in <p1, p2>")`. Behind only → fast-forward (today).
5. Everything after is today's code; `_reopen`'s layout error and "a re-plan is pending already" raise `CannotStart`.

`begin` stops with reason `the land re-plan could not start: <message>` through `_stop` (phase `land`, `land_replan.state: stopped`, escalate `decision`), printing `STOPPED: the land re-plan could not start: …`, exit 4. With no ship state at all it raises `PlatformError` with that reason (nothing to record into); `supervisor` then escalates through `units.escalate(..., "decision")`. `cplat component build replan-land` calls `begin`. The answer line and `count: 0` come from the existing `dispatch_answer` / `reopen_stop`.

Set-aside: `n` = `git diff --name-only HEAD <commit>` count; the commit message `cplat: set aside before the land re-plan of <spec id>`; the ref is never pushed or deleted by cplat.

### AC-295.6 — unit `replan`

- `units.prepare` / `reschedule`: when the ship state has `land_replan.state == "pending"` and a recorded `pre` (start ran, `replan-commit` did not), an open unit `replan` sits right after `red-tests`; it is done (checkpoint = `land_replan.commit`) once the state is `planned`. It is never derived otherwise.
- Instruction (`units` instruction text): `run the land re-plan of <spec>: build 2.4a steps 1-4 (the architect in re-plan mode with cplat component build state <n>, then cplat component build replan-commit <n>; a BLOCKER: replan-abort), commit nothing else`.
- `unit-mode.md` row: `replan` | Build 2.4a steps 1-4 (`build-replan.md`) for the pending land re-plan, nothing else.
- After its checkpoint the supervisor calls `units.prepare`, so the reopened task units appear (the committed plan now lacks their `done`).
- `commit_land` adds `assigned: {<path>: <task>}` to its `land_replans` run entry; `runs_built` prints `land re-plan: <path> joined <task> (no task listed it)` per assigned path, in addition to today's line.

## Flow

```
dispatch land (ship unit) ─Unresolvable(paths)─► back_to_build ─► landed back-to-build ─► advance: restart uncounted
ship land / dispatch land ─update-branch refused─► regenerate (ship mode) ─paths─► back to build │ clean ─► push, go on
headless /component:ship ─► land_replan_first ─► begin ─► start (set aside, checkout, merge diverged)
     │ CannotStart ─► STOPPED "the land re-plan could not start: …" (decision) ─answer─► reopen_stop, count 0
     ▼ LAND RE-PLAN (reopened / UNASSIGNED)
unit `replan` session ─► architect (re-plan mode) ─► replan-commit ─► units.prepare ─► reopened task units ─► verification ─► land
```
