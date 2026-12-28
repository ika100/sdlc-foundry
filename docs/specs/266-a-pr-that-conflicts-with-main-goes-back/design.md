# Design — 266 A PR that conflicts with main goes back to re-plan

## Decisions

- **The land decides, the build re-plans.** `cplat component ship land` turns an `Unresolvable` conflict that names paths into a recorded `land_replan` in the ship state, phase `build` and exit 3 (AC-266.1). Everything after it reuses the build's re-plan (spec 094): the pending-conflict file, the architect in re-plan mode, `replan-commit` with its check, `replan-abort`. A land re-plan is a pending conflict of kind `land` whose partner is `main`. One new command starts it: `cplat component build replan-land`.
- **Main's version of each conflicting path, taken whole (A2).** `replan-commit` merges `origin/main` into the feature branch and takes `origin/main`'s blob, whole, for every recorded path (a path main deleted is removed). It never edits a hunk or a conflict marker, so the non-goal "no script resolves markers" holds: the branch's change to those paths is dropped, and the reopened tasks build it again. Generated files, ADR index and rule registers outside the recorded paths still go through the land's resolvers (`land_merge._merge_base`). Any other conflict, or a `<<<<<<<`/`>>>>>>>` line start left in a changed file, aborts that merge and resets the branch to its head before the re-plan. That is a local reset of commits never pushed, so no force push happens.
- **Nothing on the branch changes before the re-plan is accepted (AC-266.4).** `replan-land` only writes the pending file and removes `done: true` from the reopened tasks in the working tree's `plan.md`. Only an accepted `replan-commit` commits: first the plan and the spec status, then the merge of main. A BLOCKER, a second refused check or a failed merge leaves the feature branch at the head it had before.
- **The spec goes back to `building`.** The re-plan commit sets `status: building` directly, bypassing `TRANSITIONS`, where done→building stays refused for everyone else. It adds the Changelog line `back to building: re-plan after a land conflict (spec 266)` and regenerates the spec index. Build Phases 3–6 and the dispatcher's `verification` unit then run again by their existing rules, because both key on the status and on a passing verification.md (A3).
- **The count lives in the ship state (A5).** `land_replan.count` counts the land re-plans started in the run. `replan-land` increments it. The land re-plans only while it is 0 (AC-266.5). `cplat dispatch answer` sets it to 0 (AC-266.6).
- **A land re-plan does not count toward the build's cap.** `replan.decide` (the build's once-per-task rule and its cap of 3) ignores commits with `Replan-Kind: land`, so a task-merge conflict inside the build is handled exactly as before (non-goal).
- **A land-conflict stop is recognised from facts, not wording.** Stops recorded before this spec carry free-text reasons. A stop counts as a land conflict when its ship state is in phase `land` and either carries `land_replan.state == "stopped"`, or has a reason matching `conflicts with`, or has a PR that GitHub reports `mergeable: CONFLICTING`.
- **The land re-plan runs in the session that got `back to build:`.** That is the attended ship, the headless ship, or the `land` unit in unit mode. The unit then stops, and the reopened task units, `verification` and `land` follow. This needs no new unit kind.
- **A new ADR amends ADR-089 and ADR-092 rule 4, for a ship's land only.** It is created with `cplat adr add land-conflict-goes-back-to-build --decision "A ship's land sends a conflict in a hand-written file back to the build for a re-plan of the tasks that touch it; no conflict is ever resolved by hand"`. Both old ADRs keep their text and get an "Amended by ADR-<n>" line, so their other rules stay in force and visible.
- **Supersession of AC-171.6 and AC-184.7 is recorded in plain words** (spec note): a Changelog line in specs 171 and 184 names AC-266.1. No `(replaces …)` marker is added.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/land_merge.py` | `Unresolvable.paths`; `merge_base_into(..., take_theirs=)`; `unsettled_paths()` (trial merge) | changed |
| `scripts/cplat/land_replan.py` | the land re-plan: record, start, commit step, abort, stop detection, the answer's reopening | new |
| `scripts/cplat/replan.py` | `kind` of a re-plan (trailers, history, `decide`, `check_amended`); delegates the land parts | changed |
| `scripts/cplat/buildcmd.py` | `replan-land` subcommand; `state`/`schedule` show kind and the pending land re-plan | changed |
| `scripts/cplat/ship.py` | land → back to build (exit 3) or stop (AC-266.5); `describe`; the "How this was built" block also for a land re-plan | changed |
| `scripts/cplat/runs_built.py` | the land re-plan line in the block | changed |
| `scripts/cplat/units.py` | a done task unit with a reopened task, and `verification` on a spec back in `building`, reopen; the `land` unit may stop after going back to build | changed |
| `scripts/cplat/dispatch_answer.py` | an answer to a land-conflict stop goes on from build | changed |
| prompts | `ship.md` (land exit 3), `build.md` 2.4a pointer, `build-replan.md` (land section), `unit-mode.md` (land row) | changed |

## Contract

### Ship state (`<git dir>/cplat-ship.json`), new key `land_replan`

```json
"land_replan": {
  "count": 1,                         // land re-plans started in this run (A5); absent = 0
  "state": "pending" | "planned" | "stopped",   // absent: no land re-plan open
  "pr": "https://github.com/o/r/pull/12",
  "paths": ["src/a.py"],              // conflicting paths (the land's, then replan-land's fresh ones)
  "tasks": ["t2"],                    // reopened tasks (set by replan-land)
  "pre": "<40-hex>",                  // feature head before the re-plan (set by replan-land)
  "base": "<40-hex>",                 // origin/main that replan-land saw and replan-commit merges
  "commit": "<40-hex>",               // the re-plan commit (state planned)
  "reason": "..."                     // why it stopped (state stopped)
}
```

### `cplat component ship land`

- An `Unresolvable` with non-empty `paths` while `land_replan.count` is 0 (or the key is absent): the merge attempt was aborted in `_merge_base`, so the branch holds no half-merged state. The ship state gets `land_replan = {count: <kept, 0>, state: "pending", pr, paths}`, `phase = "build"`, no escalation. Stdout ends with exactly `back to build: <PR> conflicts with main in <p1>, <p2>; re-plan of the tasks that touch them` (paths comma-separated, in git's order). **Exit 3.**
- The same with `count >= 1` (AC-266.5): `ship.escalate(reason, "decision", questions=[...])`, where `reason = "<PR> conflicts with main in <paths> again; one land re-plan was already made: rebase is a human decision"` and the question is `Send <PR> back to the build for another land re-plan? (suggested: yes, answer to re-plan again)`. `land_replan.state = "stopped"`, phase stays `land`. Prints `STOPPED: <reason>`. **Exit 1.**
- An `Unresolvable` without paths (wrong checkout, unpushed commits, 3 regeneration rounds): unchanged, the error with `CONFLICT_HINT` (AC-266.7).
- `cplat pr wait --merge` and the dispatcher's `cplat dispatch land` (fix units) are unchanged (AC-266.7).

### `land_merge`

```python
class Unresolvable(merge_lock.Conflict):
    paths: tuple[str, ...]          # the paths no resolution settles; () for a stop that is not a path conflict
def merge_base_into(repo, base_ref, run, *, label, keep_ours=(), take_theirs=()) -> list[str]
def unsettled_paths(repo, base_ref, run) -> list[str]   # trial merge, always aborted; unmerged paths not in GENERATED and not land_resolve.handles()
```

`paths` is set where `_merge_base` raises for `others`, for a generated file it cannot regenerate, for a `land_resolve.Refused` (that path), and for a failing rule-register check (the unmerged `docs/rules/` paths). Messages stay as today. `take_theirs`: after `git merge --no-commit`, each listed path gets `base_ref`'s blob (`git checkout <base_ref> -- <p>`), or is removed (`git rm -q --ignore-unmatch -- <p>`) when `base_ref` has no such path, and is staged before the remaining unmerged paths are classified.

### `cplat component build replan-land <spec>` (new)

Precondition: the ship state has `land_replan.state == "pending"`, the checkout is on the feature branch with no tracked changes, and no pending conflict exists. Otherwise exit 1 with `ERROR: …`.

1. `git fetch origin main <branch>`; a local branch behind `origin/<branch>` follows it (`--ff-only`); a local branch ahead of it is fine.
2. `paths = unsettled_paths(repo, "origin/main") ∪ (recorded paths still unmerged)`. If it is empty, `land_replan.state` is removed (`count` kept), `phase = "land"`, and it prints `NOTHING TO RE-PLAN: <branch> merges main (<base7>) without a conflict the land cannot settle; land again: cplat component ship land`. **Exit 0.**
3. Tasks: every non-gitops task whose `files` contains a path. For a path in no task's `files` (A9), take the newest first-parent commit in `merge-base(origin/main, HEAD)..HEAD -- <path>`. It names the task when its subject is `merge(<task>): …` or its message names exactly one task id (as `buildcmd._partner` (c)). Otherwise, BLOCKER.
4. BLOCKER → as `abort` below with reason `no task of the plan changed <path>; <PR> conflicts with main in <paths>`, prints `STOPPED: …`, **exit 4**.
5. Else `count += 1`, `state = "pending"`, `tasks`, `pre = HEAD`, `base = origin/main sha`. Write one pending entry per task, `{"kind": "land", "with": "main", "paths": <its paths>, "branch": <pre>, "base": <base>, "at": <pre>}`. Remove `done` from those tasks in the working tree's `plan.md`, leaving every other byte as it was. Record the run event `{"kind": "land-replan", "pr", "paths", "tasks"}` (`runs.add_to(run_id, "land_replans", …)`). Print:

```
LAND RE-PLAN <spec_id>: <PR> conflicts with main (<base7>) in <paths>
REOPENED <task>: <paths of that task>        (one line per task, plan order)
NEXT: the architect in re-plan mode with `cplat component build state <spec>`, then `cplat component build replan-commit <spec>`
```

**Exit 0.**

### `cplat component build replan-commit <spec>` with a land pending entry

- `check_amended`: for a task with a pending `land` entry, the HEAD version is compared with `done` removed, and the new version must not carry `done`. Every other rule is unchanged (only `files`, `depends_on`, `parallel_safe` of tasks that are not done; nothing else in the tree but `plan.md`). Errors: exit 1 as today.
- `commit`, in one call: (1) set spec status `building` with its Changelog line, then `spec.write_index`. (2) Commit plan.md, spec.md and the index: subject `chore(plan): <spec_id> re-plan <tasks> after a land conflict`, body `Conflicting files: …` / `Re-planned: tX (conflicts with main)`, trailers `Replan-Spec: <id>`, `Replan-Kind: land`, and per task `Replan-Task: <t> with=main branch=<pre> base=<base> paths=<p,…>`. (3) `merge_base_into(repo, <base>, run, label=<branch>, take_theirs=<all paths>)`, signed off. (4) Scan the files the merge changed for a line starting `<<<<<<< ` or `>>>>>>> `. (5) Clear pending, `land_replan.state = "planned"`, `commit = <re-plan sha>`, run `units.prepare` when a units file exists.
- (3) or (4) fails: `git reset -q --hard <pre>`, clear pending, then `abort` (below) with the reason. Prints `STOPPED: …`, **exit 4**.
- Success prints `RE-PLANNED <tasks> after a land conflict in <sha7>; merged main (<base7>) into <branch>, taken from main: <paths>`, then the schedule. **Exit 0.**

### `cplat component build replan-abort <spec> --reason TEXT` with a land pending entry

Restores the spec folder as today, so the branch is unchanged. Then `phase = "land"`, `land_replan.state = "stopped"`, `reason`. `ship.escalate("<PR> conflicts with main in <paths>; the land re-plan of <tasks> failed: <TEXT>", "decision", questions=["Send <PR> back to the build for another land re-plan? (suggested: yes, answer to re-plan again)"])`. Prints `STOPPED: <that reason>`, exit 0 (the line, not the code, tells the orchestrator, as `ESCALATE` does today).

### `cplat component build state <spec> [--json]` and `schedule`

Additive only: `replans[].kind` (`"build"` | `"land"`), `replans[].tasks[].base` (land only), `pending[].kind`, and the top-level `"land"` key (the ship state's `land_replan`, or `null`). Text adds `land re-plan: <state> (<paths>)`. A pending line reads `pending: t2 with main: src/a.py (branch <pre7>)`. `schedule` text adds `land re-plan: pending (<paths>)` while the state is pending, so a build that resumes sees it before Phase 2.

### `replan.history`

`_TRAILER = ^(\S+) with=(\S+) branch=(\S+)(?: base=(\S+))? paths=(.*)$`. A commit with `Replan-Kind: land` has `kind: "land"`, every other commit has `"build"`. `decide()` uses only `kind == "build"` entries.

### Coder reference for a land-re-planned task (`build-replan.md`)

The earlier attempt is `git diff <base>...<branch> -- <task's paths>`, which gives the branch's change to those paths since it forked from main. It is a reference only.

### Run record and the "How this was built" block

`runs.add_to(run_id, "land_replans", {"pr", "paths", "tasks", "at"})`. `runs_built.collect` adds one hand-back line per entry: `land re-plan: <PR> conflicts with main in <paths>; reopened <tasks>`. `ship._built_block` writes the block when the record has `approved_test_diffs` or `land_replans`.

### `cplat dispatch answer` (AC-266.6)

When the answer resumes the item (the `unchanged` branch, every question answered) and `land_replan.is_land_stop(state, pr_mergeable)` holds:

- The stop state, live or the newest archive, moved back in place as `ship.revive_escalated` does, gets `phase = "build"` and `land_replan = {"count": 0, "state": "pending", "pr": <st.pr>, "paths": <recorded or []>}`. The answer is recorded exactly as today.
- The output line is `answered: spec <n>; it goes on from build (re-plan after a land conflict)`, followed by the usual `Undo:` line.
- Any other stop is unchanged: `answered: spec <n>; it goes on from <phase>` (AC-266.7).

### Units (`units.py`)

- `prepare`: a done unit is invalid when it is a task unit with a task that is not `_finished` in the committed plan, or when it is `verification` and `_verified` fails. The next detection reopens it.
- `gate`: for unit `land`, when the ship state has `phase == "build"` and a `land_replan`, return None, so the session may stop and the reopened units run next.

## Flow

```
ship land ──Unresolvable(paths), count 0──► land_replan pending, phase build, exit 3 "back to build: …"
   │                                     └─ count ≥ 1 ──► escalate decision, STOPPED (AC-266.5)
   ▼
build replan-land ──BLOCKER (A9)──► phase land, escalate, STOPPED (AC-266.4)
   │  pending(kind land), plan.md: reopened tasks lose done (uncommitted)
   ▼
architect (re-plan mode) → build replan-commit ──refused twice / BLOCKER──► replan-abort → STOPPED (AC-266.4)
   │  commit plan + status building + index; merge origin/main, take main's version of the paths
   ▼
Phase 2 (reopened tasks) → Phases 3–6 (CI, verification, done) → ship pr (push, no force, same PR) → ship land (merge)
```
