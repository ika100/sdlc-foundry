# Design — 266 A PR that conflicts with main goes back to re-plan

The first build (plan.v1.md, PR #1592) shipped AC-266.1 to AC-266.7. The amendment of 2026-12-23 (#1662) adds AC-266.8 to
AC-266.10 and changes A9; the one addition the check of AC-266.2 accepts is stated in AC-266.10. Sections marked **(amended)** describe what the amendment adds or replaces. Everything
else is on `main` and stays as it is.

## Decisions

- **The land decides, the build re-plans.** `cplat component ship land` turns an `Unresolvable` conflict that names paths into a recorded `land_replan` in the ship state, phase `build` and exit 3 (AC-266.1). Everything after it reuses the build's re-plan (spec 094): the pending-conflict file, the architect in re-plan mode, `replan-commit` with its check, `replan-abort`. A land re-plan is a pending conflict of kind `land` whose partner is `main`. One command starts it: `cplat component build replan-land`.
- **Main's version of each conflicting path, taken whole (A2).** `replan-commit` merges `origin/main` into the feature branch and takes `origin/main`'s blob, whole, for every recorded path (a path main deleted is removed). It never edits a hunk or a conflict marker. The branch's change to those paths is dropped, and the reopened tasks build it again. Generated files, ADR index and rule registers outside the recorded paths still go through the land's resolvers (`land_merge._merge_base`). Any other conflict, or a `<<<<<<<`/`>>>>>>>` line start left in a changed file, aborts that merge and resets the branch to its head before the re-plan. That reset drops local commits that were never pushed, so no force push happens.
- **Nothing on the branch changes before the re-plan is accepted (AC-266.4).** `replan-land` only writes the pending file and removes `done: true` from the reopened tasks in the working tree's `plan.md`. Only an accepted `replan-commit` commits: first the plan and the spec status, then the merge of main.
- **The spec goes back to `building`.** The re-plan commit sets `status: building` directly, bypassing `TRANSITIONS`, and adds the Changelog line `back to building: re-plan after a land conflict (spec 266)`. Build Phases 3–6 and the `verification` unit then run again (A3).
- **The count lives in the ship state (A5).** `land_replan.count` counts the land re-plans started in the run. Only a `replan-land` that reopens at least one task counts one. A settlement without a reopened task (below) is no re-plan and does not count. `cplat dispatch answer` sets the count to 0 (AC-266.6).
- **A land re-plan does not count toward the build's cap.** `replan.decide` ignores commits with `Replan-Kind: land`.
- **A land-conflict stop is recognised from facts, not wording.** The ship state is in phase `land`, and either `land_replan.state == "stopped"`, a reason matching `conflicts with`, or the PR reported `mergeable: CONFLICTING`.
- **The land re-plan runs in the session that got `back to build:`.**
- ADR-166 amends ADR-089 and ADR-092 rule 4 for a ship's land. Specs 171 and 184 record the supersession in a Changelog line.
- **(amended) The spec's own `spec.md` and `plan.md` are a land resolution, like the ADR index (AC-266.8).** The ship's land passes its spec folder to `land_merge` (`Mode.own_spec`). `_merge_base` settles the two files there, from the three merge stages, never from markers. So the land merges main, pushes and lands without going back to the build. `replan-land` and `replan-commit` settle them the same way. `cplat pr wait --merge` and `cplat dispatch land` pass no spec folder, so their behaviour is unchanged (AC-266.7). The rule lives in a new text-only module, `land_specfiles.py`, as `land_resolve.py` does for the ADR index. It works on whole regions: the approved text, the status, the Changelog and the `done` marks. It never merges hunks inside the approved text, so "both sides changed it" is a stop, as AC-266.8 says.
- **(amended) A land re-plan that adopts main's criteria under a plan written for other criteria stops (AC-266.8 guard).** Settling spec.md with main's criteria can leave `plan.md`'s `spec_hash` pointing at criteria the branch no longer has. Every later `cplat spec check`, and so CI, would then be red, and no coder can fix that. So the settlement compares the hashes and stops with cause `decision`, naming the criteria that differ. This goes beyond the literal "both sides changed" clause. The branch's plan was written for its criteria, so it counts as the branch's side.
- **(amended) The stop of AC-266.8 is not a land-conflict stop.** Its reason does not say `conflicts with`, and it leaves `land_replan` alone. An answer therefore resumes the unit at `land` (AC-266.7), where the person's corrected spec settles. Sending the unit back to the build would only stop again at the same spec.md.
- **(amended) The gate samples manifest is taken from main and restamped after the reopened tasks (AC-266.9).** `replan-land` classifies `tests/cplat/fixtures/gates/manifest.yml` as "taken from main" and reopens no task for it. The restamp runs in `cplat component build resolved` once every reopened task is done: the build already calls it after each task, so the restamp needs no new prompt step. With no task reopened, it runs at once in `replan-land`. A new module `gate_restamp.py` runs `scripts/gate-samples.py check`, and then `restamp --since <base>` only when the samples are stale. A refusal stops the run (`STOPPED:`, cause `decision`) and names the capture.
- **(amended) A conflict that reopens no task is settled by `replan-land` itself.** When every conflicting path is the manifest (the land settles the spec's own files), `replan-land` merges main, restamps when needed, commits, sets phase `land` and prints `SETTLED: …`. The orchestrator then lands again, as after `NOTHING TO RE-PLAN`.
- **(amended) A path no task lists and the history assigns to no task goes to the architect (AC-266.10, A9).** `replan-land` no longer stops on it. It records the path in `land_replan.unassigned`. `cplat component build state` prints the path with the branch's change to it, because the architect has no shell and reads only what the state output gives it. The architect adds the path to the `files` of exactly one task. `replan-commit` accepts that addition even on a done task, and then reopens that task itself, so the architect never edits `done`. A BLOCKER from the architect aborts as in AC-266.4, and the abort reason names the path.
- **(amended) ADR-166 gets one Consequences bullet**, not a new ADR, because the amendment refines its decision (what "the tasks that touch it" means for a path no task lists) and no new cross-cutting pattern appears.
- **(amended) The architect prompt changes with the orchestrator prompt.** The architect's re-plan mode says "tasks that are not `done`, and nothing else", which would refuse AC-266.10's addition to a done task. `plugins/svc/agents/architect.md` and `build-replan.md` change together, within rule 6 of `docs/rules/README.md`: the changed files may not grow in total.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/land_merge.py` | `Unresolvable.paths`; `merge_base_into(take_theirs=)`; `unsettled_paths()`; **(amended)** `Mode.own_spec`, `for_spec()`, `SpecDiffers`, the own spec files settled in `_merge_base` and checked in `unsettled_paths` | changed |
| `scripts/cplat/land_specfiles.py` | **(amended)** the settlement of the spec's own `spec.md` and `plan.md` from three stages (text only) | new |
| `scripts/cplat/gate_restamp.py` | **(amended)** check and restamp the gate samples after a land re-plan, commit the manifest | new |
| `scripts/cplat/land_replan.py` | record, start, commit, abort, stop detection; **(amended)** path classification (own spec, manifest, task, unassigned), `SETTLED`, assigned tasks reopened at commit, the restamp after the reopened tasks | changed |
| `scripts/cplat/replan.py` | `kind` of a re-plan; **(amended)** `land_pending()`; `check_amended` accepts the AC-266.10 additions | changed |
| `scripts/cplat/buildcmd.py` | `replan-land`; **(amended)** `state` shows unassigned paths with the branch's diff; `resolved` runs the restamp; `replan-commit` routes on `replan.land_pending` | changed |
| `scripts/cplat/ship.py` | land → back to build (exit 3) or stop (AC-266.5); **(amended)** the land's `Mode` carries its spec folder; `SpecDiffers` → escalate `decision`, `STOPPED:`, exit 1 | changed |
| `scripts/cplat/runs_built.py`, `units.py`, `dispatch_answer.py` | as shipped | unchanged |
| prompts | **(amended)** `build-replan.md` (the architect's `unassigned:` instruction; `SETTLED`; `STOPPED:` from `resolved`), `plugins/svc/agents/architect.md` (re-plan mode) | changed |

## Contract

### Ship state (`<git dir>/cplat-ship.json`), key `land_replan`

```json
"land_replan": {
  "count": 1,                          // land re-plans started in this run (A5); absent = 0
  "state": "pending" | "planned" | "stopped",
  "pr": "https://github.com/o/r/pull/12",
  "paths": ["src/a.py"],               // every conflicting path that is not the spec's own file
  "tasks": ["t2"],                     // reopened tasks (replan-land; replan-commit adds the assigned ones)
  "unassigned": ["src/new.py"],        // (amended) paths no task lists and the history assigns to no task
  "theirs": ["tests/cplat/fixtures/gates/manifest.yml"],   // (amended) taken from main without a task
  "restamp": "<40-hex>",               // (amended) set at commit while the restamp after the tasks is due: the base it restamps from
  "pre": "<40-hex>", "base": "<40-hex>", "commit": "<40-hex>", "reason": "..."
}
```

### `cplat component ship land`

- `Unresolvable` with non-empty `paths`, `count` 0: `land_replan = {count, state: "pending", pr, paths}`, `phase = "build"`. Stdout ends with `back to build: <PR> conflicts with main in <p1>, <p2>; re-plan of the tasks that touch them`. **Exit 3.**
- The same with `count >= 1` (AC-266.5): escalate `decision`, reason `<PR> conflicts with main in <paths> again; one land re-plan was already made: rebase is a human decision`, `STOPPED: <reason>`. **Exit 1.**
- `Unresolvable` without paths: unchanged, the error with `CONFLICT_HINT`.
- **(amended)** The land's merge mode is `land_merge.for_spec(repo, st["spec"])`, so a conflict in that spec's own `spec.md`/`plan.md` is settled in the land's merge and never reaches `paths`.
- **(amended)** `land_merge.SpecDiffers` (caught before `Unresolvable`): `escalate(repo, str(e), "decision", questions=["Which text of <ids or sections> holds for <spec_id>: main's or this branch's? (suggested: main's, then re-plan with /component:plan <n>)"])`. Phase stays `land`, `land_replan` untouched, prints `STOPPED: <str(e)>`. **Exit 1.**
- `cplat pr wait --merge` and `cplat dispatch land` are unchanged (AC-266.7).

### `land_merge` (amended parts in bold)

```python
@dataclass(frozen=True)
class Mode:
    name: str; catch_up: bool; local: bool = True
    own_spec: str = ""            # (amended) repo-relative spec folder whose spec.md/plan.md the land settles; "" = none
def for_spec(repo: Path, spec_ref: str | None) -> Mode     # (amended) replace(CATCH_UP, own_spec=<rel dir>); CATCH_UP when unknown
class SpecDiffers(Unresolvable):  # (amended) paths == (); a person's decision, never a re-plan
    spec: str; criteria: tuple[str, ...]; what: tuple[str, ...]
def merge_base_into(repo, base_ref, run, *, label, keep_ours=(), take_theirs=(), own_spec="") -> list[str]
def unsettled_paths(repo, base_ref, run, own_spec="") -> list[str]
def regenerate(repo, url, watch, rounds, run, own_spec="") -> list[str]
```

- `wait_green` and `settle` pass `mode.own_spec` to `regenerate`, and `regenerate` passes it to `_merge_base`.
- **`_merge_base`:** after `take_theirs` and `keep_ours`, every unmerged path with `land_specfiles.owns(own_spec, p)` is settled. Read stages 1–3 (`git show :<n>:<p>`), write `land_specfiles.merge_spec` / `merge_plan`, then `git add`. After the own files, when spec.md or plan.md was settled, `land_specfiles.check_hash(ours_spec, merged_spec, merged_plan)` runs on the branch's spec (stage 2, or `HEAD:` when spec.md merged cleanly) and the working-tree files. A `land_specfiles.Differs` becomes `SpecDiffers` and aborts the merge as every stop does. `others` excludes the own files. The output line `settled <spec_rel>/spec.md, <spec_rel>/plan.md (spec 266)` is added to the returned lines.
- **`unsettled_paths`:** own files are excluded from the result. Their stages are run through the same `merge_spec`/`merge_plan`/`check_hash` during the trial merge, so a `SpecDiffers` is raised (after the abort in `finally`) before any re-plan starts.
- `SpecDiffers` message (no `conflicts with`, see Decisions): `<spec_id>: main and this branch both changed the approved text of spec.md (<AC ids, else sections>); which text holds is a person's decision`. Hash-guard variant: `<spec_id>: main changed the acceptance criteria (<AC ids>) after this branch's plan was written; which criteria hold is a person's decision`. plan.md variant: `<spec_id>: main and this branch both changed plan.md beyond its done marks; which plan holds is a person's decision`.

### `land_specfiles` (amended, new)

```python
class Differs(Exception):
    criteria: tuple[str, ...]      # AC ids whose lines differ between the branch and main
    what: tuple[str, ...]          # "front matter", section names, "plan.md", "acceptance criteria hash"
def owns(spec_rel: str, path: str) -> bool             # path == f"{spec_rel}/spec.md" or f"{spec_rel}/plan.md"; False for ""
def merge_spec(base: str, ours: str, theirs: str) -> str
def merge_plan(base: str, ours: str, theirs: str) -> str
def check_hash(ours_spec: str, merged_spec: str, merged_plan: str) -> None
```

- **spec.md** has three regions: the front matter with its `status:` line masked, the body with the `## Changelog` section's content masked (the approved text), and the Changelog lines.
  - Approved text, front matter and body each as a whole: masked ours == masked base → theirs; masked theirs == base or == ours → ours; otherwise `Differs`, with the AC ids whose `AC_LINE` lines differ between ours and theirs, and the differing section names, or `front matter`.
  - Status: ours' `status:` line, always.
  - Changelog: ours' lines, then theirs' lines not in ours, stable-sorted by their leading `- YYYY-MM-DD`, each line once.
  - A missing stage (added or deleted on one side) raises `Differs(what=("spec.md deleted on one side",))`.
  - The result has no conflict marker.
- **plan.md:** compare the parsed front matter with every task's `done` removed, plus the prose. ours == base → theirs' text, with each task's `done` set as in ours (`spec._set_done_in_text` / `land_replan._clear_done_in_text`, line edits). theirs == base or == ours → ours' text. Otherwise `Differs(what=("plan.md",))`. A missing stage → `Differs`.
- `check_hash`: the plan's `spec_hash` (as `spec.plan_hash` reads it, from the text) must equal the criteria hash of `merged_spec`, computed as `Spec.ac_hash` does (`spec_replace.hash_text` over the `acceptance criteria` section, whitespace-normalised, sha256[:12]). Otherwise `Differs(criteria=<AC ids differing between ours_spec and merged_spec>, what=("acceptance criteria hash",))`.

### `gate_restamp` (amended, new)

```python
MANIFEST = "tests/cplat/fixtures/gates/manifest.yml"
SCRIPT = "scripts/gate-samples.py"
def applies(repo: Path) -> bool                          # both files exist
def restamp(repo: Path, since: str, reason: str) -> tuple[bool, list[str]]
```

`restamp`:

- `[sys.executable, <repo>/SCRIPT, "check"]` exits 0 → `(True, ["gate samples match the workflow: no restamp needed"])`.
- Else `… restamp --since <since> --reason <reason>`. Exit 0 → `git add MANIFEST`, then `git commit -s -m "chore(gates): restamp the gate samples after a land re-plan (spec 266)" -- MANIFEST` with `core.git_identity`. Returns `(True, ["RESTAMPED the gate samples since <since7>: <reason>"])`.
- Exit 1 (scan, upload or artifact lines touched) → `(False, <its stderr lines>)`, nothing committed. Exit 2 → `PlatformError`.

The reason is `land re-plan of <spec_id>: main's samples, this branch's workflow change since <base7>`.

### `cplat component build replan-land <spec>`

Preconditions and step 1 are unchanged (pending `land_replan`, feature branch, clean tree, no pending conflict; fetch, `--ff-only` follow).

2. **(amended)** `paths = unsettled_paths(repo, "origin/main", run, own_spec=<spec rel dir>)` ∪ the recorded paths still changed on both sides, minus the own spec files. A `SpecDiffers` → `_stop` with its message, **exit 4**. Empty → `NOTHING TO RE-PLAN: …` as shipped, **exit 0**.
3. **(amended)** Classification of each path, in order:
   1. `gate_restamp.MANIFEST` when `gate_restamp.applies` → `theirs`.
   2. Listed in a non-gitops task's `files`, or its pre-rename name is → those tasks.
   3. The newest first-parent commit names one task (A9) → that task.
   4. Otherwise → `unassigned`. No BLOCKER here any more.
4. **(amended)** No task and no unassigned path (only `theirs`): `merge_base_into(repo, base, run, label=<branch>, take_theirs=theirs, own_spec=…)`. Then, with `theirs` holding the manifest, `gate_restamp.restamp(repo, base, reason)`. A refusal → `git reset -q --hard <pre>`, `_stop("<PR> conflicts with main in <manifest>: the gate samples need a real capture: <first refusal line>")`, **exit 4**. A merge failure → reset, `_stop`, **exit 4**. Success: `land_replan = {count}` (unchanged), `phase = "land"`. Prints `SETTLED: merged main (<base7>) into <branch>; took <theirs> from main` plus, when a restamp line exists, `; <restamp line>`, then `; land again: cplat component ship land` on the same line. **Exit 0.**
5. Otherwise: `count += 1`, `state = "pending"`, `tasks`, `unassigned`, `theirs`, `pre`, `base`; pending entries per task as shipped; `done` removed from those tasks; run event as shipped when `tasks` is non-empty. Prints:

```
LAND RE-PLAN <spec_id>: <PR> conflicts with main (<base7>) in <paths>
REOPENED <task>: <paths of that task>                                       (one per task, plan order)
UNASSIGNED <path>: no task lists it; the architect adds it to the files of exactly one task   (amended; one per path)
TAKEN FROM MAIN <path>: the gate samples are restamped after the reopened tasks              (amended; the manifest)
NEXT: the architect in re-plan mode with `cplat component build state <n>`, then `cplat component build replan-commit <n>`
```

**Exit 0.** `paths` in the first line lists every conflicting path (task, unassigned and `theirs`).

### `cplat component build state <spec> [--json]` (amended additions)

- Text, after the `land re-plan:` line, per unassigned path:

```
unassigned: <path> (no task lists it; add it to the files of exactly one task)
    <line of `git diff <merge-base(pre, base)> <pre> -- <path>`>     (at most 80 lines, each indented 4 spaces)
    … <n> more lines                                                  (only when cut)
```

  A path the branch deleted shows its deletion diff. An empty diff shows `    (no change of the branch)`.
- JSON: top-level `"unassigned": [{"path": str, "diff": str}]` (uncut), `[]` without a land re-plan.

### `replan` (amended)

```python
def land_pending(repo: Path, spec_id: str) -> bool   # is_land(pending) or (land_replan.current: state "pending", "pre" set, ship spec == spec_id)
```

`check_amended`:

- With no pending entry, it says "nothing to re-plan" only when `land_pending` is false.
- For each `unassigned` path: the non-gitops tasks of the new plan whose `files` list it must be exactly one. Otherwise the error is `unassigned path <p> must join the files of exactly one task (now: none)`, or `(now: t1, t3)`.
- A task done at HEAD is accepted when it differs from HEAD only by `files` gaining unassigned paths (old files ⊆ new files, new − old ⊆ unassigned) and by `done` (kept or removed). Any other difference is `task <t> is done and changed`, as before.
- Every other rule is unchanged.

`commit` and `abort` route to `land_replan` when `land_pending` holds (was: `is_land(pending)`).

### `cplat component build replan-commit <spec>` with a land re-plan (amended additions)

Before step (1) of the shipped contract:

- Each task holding an unassigned path is "assigned". It loses `done` in the working tree's `plan.md` (`_clear_done_in_text`) and joins `order`, with a pending entry `{"kind": "land", "with": "main", "paths": <its unassigned paths>, "branch": pre, "base": base, "at": pre}` and a `Replan-Task` trailer.
- `land_replan.tasks` becomes the union in plan order.
- A run event `land_replans` `{pr, paths: <unassigned>, tasks: <assigned>, at}` is added when assigned tasks exist.

Step (3) merges with `take_theirs = paths` (task, unassigned and `theirs` paths alike) and `own_spec`. A `SpecDiffers` there is a failure like any other: reset to `pre`, `abort`, **exit 4**. With `theirs` holding the manifest, `land_replan.restamp = base` is set in step (5). The success line is unchanged.

### `cplat component build replan-abort` with a land re-plan (amended)

- The escalation reason is `<PR> conflicts with main in <paths>; the land re-plan of <tasks> failed: <TEXT>`.
- With unassigned paths it adds ` (no task lists <unassigned>)` before `: <TEXT>`.
- With no task it reads `the land re-plan failed`.

### `cplat component build resolved <spec> <task>` (amended)

After the shipped output, when `land_replan.state == "planned"`, `restamp` is set and every task of `land_replan.tasks` is done in the plan, it runs `gate_restamp.restamp(repo, restamp, reason)`:

- Success prints its line, then removes `restamp`. **Exit 0.**
- A refusal: `_stop("<PR> conflicts with main in <manifest>: the gate samples need a real capture: <first refusal line>")` prints `STOPPED: …`. **Exit 4.** The branch keeps the rebuilt tasks; nothing is reset.

### `replan.history`, coder reference, run record, `cplat dispatch answer`, units

As shipped:

- `_TRAILER` takes an optional `base=`; `kind` comes from `Replan-Kind`.
- The coder reference is `git diff <base>...<branch> -- <paths>`.
- The block line is `land re-plan: <PR> conflicts with main in <paths>; reopened <tasks>`.
- The answer line is `answered: spec <n>; it goes on from build (re-plan after a land conflict)`. `reopen_stop` builds a fresh `land_replan` (count 0, pending, pr, recorded paths), so `unassigned`/`theirs`/`restamp` never carry over. The recorded paths of a stop from before the amendment may include the spec's own files: step 2 drops them.
- `units.prepare` reopens task units whose task lost `done`, which now includes assigned tasks.

## Flow

```
ship land ── own spec.md/plan.md conflict ──► settled in the land's merge (AC-266.8) ──► push, checks, merge
   │            └─ both sides changed approved text / hash guard ──► SpecDiffers: escalate decision, STOPPED, exit 1
   ├─Unresolvable(paths), count 0──► land_replan pending, phase build, exit 3 "back to build: …"
   └─ count ≥ 1 ──► escalate decision, STOPPED (AC-266.5)
   ▼
build replan-land ── classify: manifest → theirs · listed/history → task · else → unassigned
   │  only theirs ──► merge main, restamp, phase land, "SETTLED: …; land again" (AC-266.9)
   ▼  pending(kind land), reopened tasks lose done (uncommitted)
architect (re-plan mode; `state` shows unassigned paths with the branch's diff) → build replan-commit
   │  check: unassigned path in exactly one task's files; a done task may gain it (AC-266.10)
   │  assigned tasks lose done; commit plan + status building; merge main, take main's version, settle own spec files
   │──refused twice / BLOCKER──► replan-abort → STOPPED naming the paths (AC-266.4)
   ▼
Phase 2 (reopened + assigned tasks; last `resolved` restamps the gate samples, AC-266.9) → Phases 3–6 → ship pr (push, same PR) → ship land
```
