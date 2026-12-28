# Design — 254 Approve and ship overlaps the spec landing

## Decisions

- **`cplat spec land <id> --detach` does the publish in the foreground and starts the CI wait and merge as a detached `cplat spec land <id> --background`** (hidden flag), in the pattern of spec 252's `sysrelease_waiter`: its own log, a record file, and every reader derives the state from GitHub, the pid and the log (AC-254.2). The prompt always passes `--detach` for "Approve and ship". `cplat` reads `CPLAT_SPEC_LAND_OVERLAP`, so the fallback needs no prompt branch (AC-254.12).
- **A third land mode, `land_merge.REMOTE`: catch-up as `CATCH_UP`, but it never touches the checkout** (AC-254.4). After the merge it deletes the remote branch and runs no local step. A conflict that `CATCH_UP` would regenerate in the checkout stops it as `Unresolvable`, because the regeneration merges inside the working tree that the ship is using. A spec PR holds only `docs/specs/<id>/`, so such a conflict practically never happens. This extends ADR-100 (one land path, a stated mode). ADR: `spec-land-overlaps-the-ship`, created with `cplat adr add` (see the architect's report).
- **The ship joins the land in `cplat component ship pr`, before its local CI and its push** (A1, AC-254.5). That is the first push of `feature/<id>`. `cplat component ship land`'s push of local commits calls the join too, which is a no-op once joined. No other ship step pushes `feature/<id>`: gitops pushes go to another repo.
- **The join merges `origin/main` into `feature/<id>` and keeps the branch's side of `docs/specs/<id>/`** (AC-254.6). The spec PR was squash-merged, so `main` and the branch both added `docs/specs/<id>/spec.md` (an add/add conflict), and `/component:build` Phase 0 has since set the branch's copy to `building`. The join first checks that the spec on `origin/main` is byte-for-byte the spec the land pushed (`<head>:docs/specs/<id>/spec.md`). Then the branch's copy is a strict continuation of it, and taking ours for that folder is the one right answer. Conflicts in generated files and in the files `land_resolve` handles are settled as the land settles them: the merge part of `land_merge.regenerate` moves into `land_merge.merge_base_into`, which both call. Any other conflict stops the join.
- **Departs from the literal wording of AC-254.6, "reads the same on `origin/main` and on the branch":** the join compares `origin/main` with the branch's own spec commit (the land's pushed head). Build Phase 0 commits `status: building` on the branch before the join, so the branch tip cannot read the same, and that difference is the ship's own step. The comparison still proves what the criterion guards: the spec that landed is the spec the ship built against.
- **"`cplat spec set-status` away from approved" (AC-254.8) means a move to `draft` or `superseded`.** `building` is the ship's own next status (build Phase 0) and keeps the land going. The amend path always moves the spec to `draft` first (`/component:spec` C.2). In addition, the background land re-reads the spec just before it merges: status `approved` or `building`, and the same criteria hash as at the start (`Spec.ac_hash()`). If either differs, it stops itself. So an edit made without `set-status` never merges either.
- **A failed land is one `cplat next` item of a new kind `spec-land` (group `stopped`).** Its option runs `cplat spec land <id>` and then `/component:ship <n>` (AC-254.7). The ship's escalation item for the same spec is dropped, so the person sees one item, not two.
- **A foreground `cplat spec land` on a branch the ship works on never loses or publishes the plan.** While a land record or an unfinished ship state of the spec exists in the checkout, the foreground land uses `REMOTE` (no switch, no pull, no `git branch -D` of the plan commits). It pushes only the land's recorded head, and only when `origin/feature/<id>` does not contain it yet. Without a record, it refuses a push range that touches files outside `docs/specs/<id>/`. This recovers AC-254.7 without the plan commits entering the spec PR (AC-254.5).
- `cplat spec approve` deletes a stale record of the spec, so that a re-approved spec starts clean after AC-254.8.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/spec_land_bg.py` | the background land's record, spawn, status (from GitHub + pid + log), stop, overlap switch, `cplat next` items | new |
| `scripts/cplat/spec_land_join.py` | the ship's join: wait for the land, wait for the remote branch to go, verify the spec, merge `origin/main`, the stop exceptions | new |
| `scripts/cplat/land_merge.py` | `Mode.local`, `REMOTE`; `cleanup(..., local=)`; no in-checkout regeneration for a non-local mode; `merge_base_into` (extracted from `regenerate`) | changed |
| `scripts/cplat/pr.py` | `wait(..., before_merge=)` passed through to `land_merge.settle`; the already-merged path honours `mode.local` | changed |
| `scripts/cplat/spec_pr.py` | `land(..., detach=, background=)`, the push guard, the mode choice | changed |
| `scripts/cplat/spec.py` | `land --detach` / hidden `--background`; `set-status draft|superseded` stops the land; `approve` clears the record | changed |
| `scripts/cplat/ship.py` | join in `open_pr` and in the land phase's push; `set_phase` guard; `STOPPED:` output | changed |
| `scripts/cplat/nextstate.py`, `nextquestions.py`, `nextscreen.py` | the `spec-land` item, its question, its screen words; one item per spec | changed |
| `plugins/component/commands/spec.md`, `ship.md` | F's four options, B asks F before publish, "Approve and ship" starts the ship at once; ship reacts to `STOPPED:` | changed |

## Contract

### `cplat spec land` (AC-254.2, AC-254.4, AC-254.7, AC-254.12)

```text
cplat spec land <id>               foreground, as today (mode CATCH_UP), except the overlap case below
cplat spec land <id> --detach      publish in the foreground, then CI wait + merge in a detached process
cplat spec land <id> --background  hidden (argparse.SUPPRESS): what the detached process runs
```

`--detach` (spec must be `approved`, else exit 1 as today):

1. `CPLAT_SPEC_LAND_OVERLAP=0` → first line `overlap off (CPLAT_SPEC_LAND_OVERLAP=0): landing in the foreground`, then exactly the foreground land (mode `CATCH_UP`, local cleanup included), same output and exit code. No record is written.
2. Otherwise: `publish` (commit, push, review request or assignee, issue comments), then the approval review or the owner comment, then `gh pr ready`, exactly as `land` does today. Then `spec_land_bg.start(...)`, and on stdout:
   `spec PR <url>: landing in the background (pid <pid>, log <log>)`
   Exit 0. Nothing after the push waits on CI. The command returns within 15 s of the push.
3. `spawn` raising `OSError` → `ERROR: cannot start the background land of <id>: <e>` with hint `run cplat spec land <id> (foreground)`. Exit 1, no record.

`--background` (the detached process; cwd the checkout, env without `appship_driver.SCRUBBED`):

```text
ok, lines = pr.wait(root, <pr number>, True, 3600, 20, ship.QUEUE_TIMEOUT, mode=land_merge.REMOTE,
                    before_merge=lambda: spec_land_bg.unchanged(root, spec_id))
ok   -> lines + milestones.spec_approved(...) printed; exit 0
!ok  -> lines printed (the last one is the result line spec_land_bg.last_result finds); exit 1
```

It never runs `git switch`, `git pull`, `git merge`, `git checkout`, `git reset`, `git branch -D` or any push. It deletes the remote branch (`gh api -X DELETE repos/<slug>/git/refs/heads/feature/<id>`) after a merge GitHub accepted.

Foreground `cplat spec land <id>` in the overlap case. The overlap case is a record `spec_land_bg.load(root, id)` exists, or `ship.load_state(root)` names this spec with a phase other than `done`. Then:
- mode `REMOTE` (no local cleanup);
- push: when the record's `head` is an ancestor of `origin/feature/<id>` (after `git fetch -q origin feature/<id>`), nothing is pushed. Otherwise `git push origin <head>:refs/heads/feature/<id>` (never forced). Without a record, the range `origin/<branch>..HEAD` (or `origin/main..HEAD` when the remote branch is gone) must touch only `docs/specs/<id>/`, else `ERROR: feature/<id> holds commits outside docs/specs/<id>/: the spec PR would carry them` with hint `land the spec from a branch with only its spec commits`, exit 1, nothing pushed.
- On success the record (if any) keeps its fields; `pid` is set to `null`. The join then reads `merged` from GitHub.

### `cplat spec set-status` / `cplat spec approve` (AC-254.8)

- `set-status <id> draft|superseded`: after the status is saved, `spec_land_bg.stop(root, id, f"spec {id} changed while landing: approve it again")`. With a live land process, it also prints `stopped the background land of spec PR <url>`. Without a record, nothing changes.
- `approve <id>`: after the approval, `spec_land_bg.clear(root, id)`.

### `spec_land_bg` (new)

```python
DIR = "cplat-spec-land"                     # under core.git_dir(root)
SWITCH = "CPLAT_SPEC_LAND_OVERLAP"          # "0" turns the overlap off
NO_RESULT = "the land process ended without a result"
CHANGED = "spec {id} changed while landing: approve it again"

def overlap_on() -> bool                    # os.environ.get(SWITCH, "").strip() != "0"
def record_path(root: Path, spec_id: str) -> Path      # core.git_dir(root) / DIR / f"{spec_id}.json"

def spawn(argv: list[str], cwd: Path, log: Path) -> int
    # SEAM. argv logical ["cplat", "spec", "land", id, "--background"]; Popen(detached.refuse_ephemeral(
    # [*detached.cplat_cmd(), *argv[1:]]), cwd=cwd, env=os.environ minus appship_driver.SCRUBBED, stdin=DEVNULL,
    # stdout=log (append), stderr=STDOUT, start_new_session=True).pid. Raises OSError.
def alive(pid: int | None) -> bool          # SEAM. appship_proc.alive(pid, marker="spec land")
def pr_state(url: str) -> str | None        # SEAM. sysrelease_waiter.pr_state(url): "merged" | "open" | "closed" | None
def kill(pid: int) -> None                  # SEAM. os.killpg(pid, SIGTERM); ProcessLookupError ignored

def start(root: Path, spec, info: dict) -> dict
    # info: {"pr": int, "url": str} from publish. log = headless.log_dir(root) / f"{%Y-%m-%d_%H%M%S}-spec-land-{id}.log"
    # pid = spawn(...); writes the record atomically (dispatch_state.write_json) and returns it.
def load(root: Path, spec_id: str) -> dict | None     # None when missing or unreadable
def clear(root: Path, spec_id: str) -> None           # deletes the record; missing is fine
def stop(root: Path, spec_id: str, reason: str) -> dict | None
    # record present: kill(pid) when alive(pid); writes "stopped": {"at": iso, "reason": reason}; returns the record
def unchanged(root: Path, spec_id: str) -> tuple[bool, list[str]]
    # the before_merge check: spec status in (approved, building) and ac_hash() == record["ac_hash"] -> (True, []);
    # else writes "stopped" with CHANGED and returns (False, [f"STOPPED: {CHANGED}"])
def last_result(log: str | None) -> str
    # sysrelease_waiter.last_result(log), with its NO_RESULT replaced by this module's NO_RESULT
def status(root: Path, spec_id: str) -> dict
    # {"state": "none" | "changed" | "merged" | "landing" | "not-merged" | "unknown", "reason": str | None,
    #  "url": str | None}, in this order:
    #   no record -> none;  record["stopped"] -> changed, reason stopped.reason;  pr_state == "merged" -> merged;
    #   alive(pid) -> landing;  pr_state in (open, closed) -> not-merged, reason last_result(log);  else unknown
    # at most one pr_state call.
def next_items(root: Path, slug: str) -> list[dict]
    # one item per record under DIR whose status is "not-merged" (item below); never raises
```

Record `<git dir>/cplat-spec-land/<spec_id>.json`, written by `start`, `stop`, `unchanged` and the foreground recovery (`pid: null`), deleted by `clear` and by a successful join:

```json
{"spec": "254-approve-and-ship-overlaps-the-spec", "pr": 1502, "url": "https://github.com/acme/shop-api/pull/1502",
 "branch": "feature/254-approve-and-ship-overlaps-the-spec", "head": "<40-hex sha pushed>", "ac_hash": "a012cb16f523",
 "pid": 51234, "log": "/Users/x/.cache/sdlc-foundry/headless/shop-api/2026-12-15_101500-spec-land-254-….log",
 "started": "2026-12-15T10:15:00", "stopped": {"at": "2026-12-15T10:16:02", "reason": "spec 254-… changed while landing: approve it again"}}
```

(`stopped` only after a stop.)

### `land_merge` / `pr` (AC-254.4)

```python
@dataclass(frozen=True)
class Mode:
    name: str
    catch_up: bool
    local: bool = True          # False: never touches the checkout (no regeneration, no local cleanup)

CATCH_UP = Mode("catch-up", True); RELEASE = Mode("release", False); REMOTE = Mode("remote", True, False)

def cleanup(repo, url, run, local: bool = True) -> list[str]     # local=False: the remote branch only
def merge_base_into(repo: Path, base_ref: str, run, *, label: str, keep_ours: tuple[str, ...] = ()) -> list[str]
    # `git merge --no-ff --no-commit <base_ref>` in the checkout; GENERATED files regenerated and land_resolve paths
    # resolved as regenerate does today; every path under a keep_ours prefix restored from HEAD (`git checkout HEAD --`)
    # and added; any other conflict -> merge aborted, Unresolvable(f"{label} conflicts with {base} in <paths>: ...");
    # commit signed off (core.git_identity). base_ref already an ancestor of HEAD -> no merge, returns
    # [f"{label} already contains {base_ref}"]. Returns the line(s) saying what was merged/regenerated.
```

- `regenerate(...)` keeps its signature and behaviour, and calls `merge_base_into` for its merge part.
- With `not mode.local`, every place that would call `regenerate` raises `Unresolvable(f"{url} conflicts with {base}: a background land does not touch the checkout")`. These are `wait_green`, after `merge_lock.Conflict` in `settle`, and after a `conflicting` merge.
- `settle` calls `cleanup(repo, url, run, local=mode.local)`.
- `pr.wait(repo, pr, merge, timeout, interval, queue_timeout, slug=None, mode=CATCH_UP, before_merge=None)` passes `before_merge` to `settle`. The "already merged" path calls `cleanup(..., local=mode.local)`.

### The join (AC-254.5–AC-254.8)

```python
class Stopped(PlatformError): ...                 # .reason is the text after "STOPPED: "
class NotLanded(Stopped): ...                     # f"spec PR {url} did not land: {reason}"
class SpecChanged(Stopped): ...                   # spec_land_bg.CHANGED
class BranchKept(Stopped): ...                    # f"spec PR {url} merged, but origin still has {branch} after 60 s"
class SpecDiffers(Stopped): ...                   # f"spec {id} on origin/main differs from the approved spec {head[:7]}"

def guard(root: Path, spec_id: str) -> None       # status "changed" -> SpecChanged; otherwise nothing (no gh call)
def join(root: Path, spec_id: str, *, timeout: float = 3600, poll: float = 10, cleanup_wait: float = 60,
         sleep=time.sleep) -> list[str]
```

`join`:

1. No record → `[]`. Status `changed` → `SpecChanged`.
2. `landing` or `unknown` → one line `waiting for spec PR <url> to land (log <log>)`, then poll every `poll` s up to `timeout`. Still not merged at the timeout → `NotLanded` with reason `still landing after <timeout> s` (or the `unknown` reason).
3. `not-merged` → `NotLanded(url, last_result(log))`. The record stays (it feeds the `cplat next` item).
4. `merged` → poll `git ls-remote --exit-code --heads origin <branch>` until it is gone, at most `cleanup_wait` s, then `BranchKept`.
5. `git fetch -q --prune origin main`. `origin/main:docs/specs/<id>/spec.md` and `<head>:docs/specs/<id>/spec.md` must have the same blob id, else `SpecDiffers`.
6. Tracked files with uncommitted changes → `Stopped("feature/<id> has uncommitted changes: commit them, then run the step again")`.
7. `land_merge.merge_base_into(root, "origin/main", ship.run, label=branch, keep_ours=(f"docs/specs/{id}/",))`. `Unresolvable` → `Stopped(str(e))`.
8. Delete the record. Return `[f"spec PR {url} landed; merged origin/main into {branch}"]` plus the merge lines.

It never rebases, never pushes, never forces.

Ship hooks:
- `open_pr`: `spec_land_join.join(repo, st["spec"])` right after the branch check, before `run_ci` and the push. The lines are printed through `say`.
- The land phase's push of local commits (`ship.py`, the function around the `git push -q origin <branch>` of the land phase) calls `join` before it pushes.
- `set_phase`: `spec_land_join.guard(repo, st["spec"])` before the phase is saved.
- On `Stopped` in `pr`, `phase` or `land`: `escalate(repo, e.reason, "decision")`, then stdout `STOPPED: <e.reason>`, exit 1. Nothing is pushed and the local commits stay.

Output lines the testers can rely on:
- `STOPPED: spec PR <url> did not land: <the land's last result line>`
- `STOPPED: spec <id> changed while landing: approve it again`

### `cplat next` (AC-254.7)

`nextstate._collect` reads `spec_land_bg.next_items(repo_dir, slug)` as one more source: its own `_Task`, waited for as source `github`, kinds `["spec-land"]`, default `[]`. Item:

```python
{"id": f"spec-land:{slug}:{spec_id}", "kind": "spec-land", "stage": "Spec", "group": "stopped",
 "object": needs._obj("spec", slug, spec=spec_id, url=url), "since": started,
 "what": f"spec PR {url}", "reason": f"did not land: {reason}",
 "command": f"cplat spec land {spec_id}", "resume": f"/component:ship {n}",   # n: the spec number without zeros
 "cwd_repo": slug, "consequence": None, "way_back": None}
```

- `nextstate`: `GROUP_OF["spec-land"] = "stopped"`; `"spec-land"` in `KINDS` after `follow-up`. An `escalation` item whose `object.spec` equals a `spec-land` item's spec is dropped (one stopped item per spec). The existing `taken` logic then gives no `ship` item for it. `deferred_stops` keeps it, like the escalation it replaces.
- `nextquestions._stopped`, kind `spec-land`: question id = item id, header `Spec PR`, text `f"{what} {reason}. Land it again and resume the ship?"`. Options: `land-again` "Land again and resume" with `steps: [item["command"], item["resume"]]`, then "Show details", then "Later". `actions(item)` → `[{"what": "merge", "target": f"spec PR {url}", "undo": None}]`.
- `nextscreen`: `_ALSO["spec-land"] = ("spec PR not landed", "spec PRs not landed")`, `_KIND_STAGE["spec-land"] = "Spec"`.

### `/component:spec` and `/component:ship` (AC-254.1, .3, .9, .10, .11, .12)

- F, no open questions: one AskUserQuestion with the options "Approve and ship (Recommended)", "Approve only", "Change an assumption", "I'll review the file first".
  - **Approve only** → A as today: approve, commit, `cplat spec land <id>`, hand-over through `cplat next --json`.
  - **Approve and ship** → A.1–A.2, then `cplat spec land <id> --detach`. Show its output and stop on failure. Then read `${CLAUDE_PLUGIN_ROOT}/commands/ship.md` and follow it with `<n>` at once, with no `cplat next` round and no further question. With `CPLAT_SPEC_LAND_OVERLAP=0` the same command lands in the foreground, and the ship follows the same way.
  - **Change / Review** → as today. A draft never published is published first (`cplat spec publish <id>`).
- B: step 5 commits, then goes to F. `cplat spec publish` runs in B only when Q asked questions (AC-254.10). In F it runs only for Change and Review, so an approved-at-once spec has one push, the land's (AC-254.9).
- `ship.md`: a `STOPPED:` line from `cplat component ship pr|phase|land` means `cplat` already stopped the run. Print it and `cplat component ship status`, then end with the Escalate hand-over (`cplat next --json --until dev`). No `shared:diagnose` and no second escalation.
- Neither prompt grows in bytes (rule 6 of `docs/rules/README.md`), or the task raises the baseline as the README says.
