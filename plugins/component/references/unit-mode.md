# Unit mode

`cplat headless` runs a ship or build as short sessions, one **unit** each (`--unit <unit>` of `/component:ship` or `/component:build`). This file is the only place the per-unit rules are written. Follow your unit's rules and nothing else.

**Permissions:** the session is granted the run allowlist: the feature branch, `commit -s`, `git rm` of tracked files (never forced), push without force and the PR; force pushes, default-branch pushes and merges outside `cplat component ship land` are refused (ADR-076).

## Units

| Unit | What you do |
|---|---|
| `plan` | Follow `plan.md` unattended and commit it. In a ship, then `cplat component ship phase build`. |
| `red-tests` | Build Phases 0 and 1: pre-flight, the failing acceptance tests, the test review and `cplat component build reviewed`. |
| `replan` | Build 2.4a steps 1-4 (`build-replan.md`). |
| `batch:<id>,<id>…` | Build Phase 2 for these tasks as one parallel batch: worktree probe, one coder per task (one message, `isolation: "worktree"`), each merged with `cplat component build merge` in order; a refused merge follows Phase 2's re-plan rule. Then `cplat spec task-done <spec> <id>` per merged task and Phase 2's commit. A failed probe: `build-worktree-fallback.md`. |
| `task:<id>,<id>…` | Build Phase 2 for each task in turn, sequential: no probe, no batch, a done one skipped. Per task `cplat spec task-done <spec> <id>` and Phase 2's commit. |
| `verification` | Build Phases 2.5 to 6. In a ship, then `cplat component ship phase pr`. |
| `land` | In a ship, the ship phases `pr`, `land` and `deploy`, without `cplat component ship finish`; `back to build:` → land re-plan (`build-replan.md`), stop. In a build, the PR phase. |

## Rules for every unit

- `cplat component ship unit` prints the state; stop as soon as your unit is done.
- Never start another unit, because a unit is one short session.
- Commit what is done before every stop, so the next session starts clean.
- `wait <command> ended: …` start lines are the result of the wait the previous session started; act on them as your phase says, never restart the wait, because it already ended.
- Escalate as the command says (`cplat component ship escalate` in a ship, `cplat platform runs end --outcome escalated` in a build).