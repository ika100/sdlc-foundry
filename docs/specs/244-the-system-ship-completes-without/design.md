# Design — 244 The system ship completes without waiting on a docs-only PR

## Decisions

- The completion PR (`docs(spec): <id> done`) gets its own module, `appship_done.py`, with an "open" part and a "merge" part. `appship_joint.land` calls the open part during the dev wait; `appship.complete` calls the open part (it reuses an open PR) and then the merge part. A run without a dev PR, or one started with `--until repos`, never reaches `land`, so `complete` opens the PR itself as it does today (AC-244.7).
- The completion change is built in a worktree, `<git dir>/cplat-app-ship/<spec>-done`, on branch `docs/done-<spec>` cut from `origin/main`. This follows the pattern of `_staging_pr`. `land` needs the main checkout on `main`: `install_operators` diffs `HEAD~1..HEAD` and `dev_merged` records `HEAD`, so the checkout cannot switch branches during the dev wait. The PR content (the three files, the commit message, the title and the body) stays as it is today.
- Opening during `land` never fails `land`. When it cannot open (a `gh` or `git` error), `land` prints one line and goes on, and `complete` opens the PR as it does today. The saving is lost, but no step is lost.
- A red end of `land` closes the open completion PR. This means exit 1 for any reason: dev Argo CD red, a dev smoke red, the staging PR red, staging Argo CD red or a staging smoke red. `cplat system ship escalate` closes it too (this is the driver's path after three `land` timeouts), and so does `cplat system ship finish` of a run that is not `done`. A red completion PR in `complete` stays open and escalates as today (AC-244.6, a guard).
- A rebuilt PR is pushed with `--force-with-lease` to its own `docs/done-<spec>` branch, so the PR and its URL stay the same (AC-244.5: "does not open a second one"). The branch is bot-owned and holds only generated docs changes. The merge slot's rule "never rebase" is about merging, and it still holds: if the PR conflicts at merge time, the run escalates through the existing `Conflict` path.
- No ADR. This is a change of order inside the system ship and does not outlive this feature.
- Departs from note "split `complete` … called from `appship_joint.land` after `dev_merged` is recorded": the open runs right after the dev PR merged and `main` is pulled, before `install_operators` and before `dev_merged` is recorded, as A2 asks. That gives the PR's CI the longest overlap. A crash between the open and the record is safe, because a rerun of `land` reuses the PR that the state records.
- Departs from AC-244.6's quoted reason `completion PR <url> red`: the reason stays as today's `red_reason` builds it, `completion PR <url> is red: <first failed check>`. The criterion is a guard ("as today"), and changing the wording would break the readers of the escalation text. Tests match `completion PR <url>` and `red`.
- Note "drop the re-query of the merged dev PR's checks": t1 traces where it comes from in the `complete`/`finish` path and drops it if nothing reads the result. If no such call exists in cplat (it may come from the coordinator's own commands), the PR says so. This is not a criterion.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/appship_done.py` | build, open, reuse, rebuild, close and merge the completion PR | new |
| `scripts/cplat/appship.py` | `complete` uses `appship_done`; the `escalate` and `finish` subcommands close an open completion PR; usage text | changed |
| `scripts/cplat/appship_joint.py` | `land` opens the PR during the dev wait and closes it on a red end | changed |
| `scripts/cplat/appship_wait.py` | the `ESCALATED:` block names a closed completion PR | changed |

## Contract

### Run state (`<git dir>/cplat-app-ship.json`)

- `completion_pr`: `str` URL of the open completion PR. Set when it is opened or reused. Removed when it is closed.
- `completion_closed`: `{"pr": str, "reason": str}`. Set when the run closes the PR. Kept, so that the escalation report names it. Removed when a new completion PR is opened.

### `appship_done` (Python)

```python
BRANCH = "docs/done-{spec}"

def worktree(gitops: Path, spec_id: str) -> Path            # <git dir>/cplat-app-ship/<spec>-done

def ensure(gitops: Path) -> tuple[str, list[str]]:
    """Open, reuse or rebuild the completion PR; record `completion_pr`; return (url, lines). Raises PlatformError."""

def open_early(gitops: Path) -> list[str]:
    """`land`'s call: ensure(), with every exception turned into one line. Never raises."""

def close(gitops: Path, reason: str) -> list[str]:
    """Close the recorded open completion PR unmerged. No-op ([]) without one. Never raises."""

def merge(gitops: Path, timeout: float) -> tuple[bool, list[str]]:
    """ensure(), then appship_merge.land(gitops, url, "complete", timeout, INTERVAL). On red: escalate as today."""
```

`ensure` decides in this order:

1. `completion_pr` is recorded and `gh pr view <url> --json state,mergeable` says:
   - `MERGED`: return it. `appship_merge.land` then returns at once.
   - `OPEN` and `mergeable` is not `CONFLICTING`: reuse it. Poll up to 3 times, 2 s apart, while the value is `UNKNOWN`, as `appship_merge.merge` does. If it is still `UNKNOWN`, reuse the PR: the merge's `Conflict` path guards it.
   - `OPEN` and `CONFLICTING`: rebuild it (step 3) on the same branch and PR.
   - `CLOSED`, or the view fails because the PR does not exist: drop the record and go on to step 2 (A4: no reopen).
2. Nothing is recorded: if `gh pr list --head docs/done-<spec> --state open` finds a PR, record and reuse it. Otherwise build (step 3), push with `-u` and open it with `appship.open_pr` (today's title and body).
3. Build: `git worktree add -q -B docs/done-<spec> <worktree> origin/main` (after a `git fetch -q origin`, replacing an old worktree). In the worktree, run today's change: spec `approved` → `building` → `done` (the same `specmod.set_status` arguments), `scripts/plan.py done <spec> <repo>` through devbox for each run repo that the plan does not yet mark done, and `specmod.write_index`. Then `git add -A` and today's commit message `docs(spec): <spec> done`, signed off. A rebuild pushes with `git push -q --force-with-lease origin docs/done-<spec>`.

### Output lines (stdout of `land`, `complete`, `escalate` and `finish`)

| When | Line |
|---|---|
| opened during `land` (AC-244.1) | `completion PR <url> opened; its checks run during the dev wait` |
| reused during `land` (AC-244.5) | `completion PR <url> reused; its checks run during the dev wait` |
| rebuilt (AC-244.5) | `completion PR <url> rebuilt on main <sha7>: it conflicted with main; its checks run again` |
| not opened during `land` | `completion PR not opened during land (<first line of the error>): complete opens it` |
| closed (AC-244.4) | `completion PR <url> closed unmerged: <reason>` |

When `complete` opens the PR itself (AC-244.7: no `land`), it prints no extra line: its output is today's report.

### Close (AC-244.4)

`gh pr close <url> --delete-branch --comment "<comment>"`, where `<comment>` is:

```
Closed unmerged by /system:ship: <reason>. The spec stays '<status on main>' on main; a resumed run opens a new completion PR (spec 244).
```

After that, the worktree is removed (`git worktree remove --force`), the local branch is deleted, `completion_pr` is removed and `completion_closed` is set. `<reason>` is:

- in `land`: the run's `escalated` text after the red end;
- in `escalate`: the given reason;
- in `finish`: `the run ended before complete`.

A failing `gh pr close` gives the line `completion PR <url> not closed (<error>): close it by hand` and keeps `completion_pr`.

### Where the calls go

- `appship_joint.land`:
  - Right after `_land_pr` merged the dev PR (main is pulled) and before `install_operators`: `lines += appship_done.open_early(gitops)`.
  - In the resume branch (`dev_merged` already set): after `_land_main`, when `not st.get("dev_landed")`, the same call (AC-244.5: it reuses the PR, or opens a new one after A4).
  - `land` becomes a thin wrapper around today's body (`_land`). When `_land` returns `waits.RED`, the wrapper adds `appship_done.close(gitops, <state.escalated>)` to its lines. Exits 0, 2 and 3 leave the PR open.
- `appship.complete`: after the `until`, `needs_land` and repos-open checks, and after computing `plan_stale` from the main checkout (the done commit is not on main yet), it calls `appship_done.merge(repo, timeout)`. On `(False, lines)` it returns `(False, lines)`: the state is already escalated with `red_reason("completion PR", url, lines)`. On success: `_land_main`, phase `done`, the run record and the final report, as today. `_guard_clean` and `_switch` leave `complete`, because the main checkout is no longer touched.
- The `escalate` subcommand: after `state.escalate`, print `appship_done.close(repo, reason)` lines before the state table.
- The `finish` subcommand: before `state.finish`, if the state's phase is not `done`, print `appship_done.close(repo, "the run ended before complete")` lines.
- `appship_wait.escalated_lines`: after the first `ESCALATED:` line, add `completion PR <pr> closed unmerged: <reason>` when `completion_closed` is set.

### Timing (AC-244.2, AC-244.3)

The merge part uses today's check watch unchanged (`appship_merge.land` → `ship.wait_checks`). When every check has already finished, the first poll returns and the slot merges. There is no sleep before the merge. When checks still run, it waits only for those (AC-244.3).

### Test fake

The fake `gh` in `tests/cplat/test_appship_097.py` (shared by the 144 tests) gains:

- `pr close <ref> [--delete-branch] [--comment C]`: sets the PR's state to `CLOSED`, logs the call and deletes the branch on the origin with `--delete-branch`;
- `pr comment`: logged, no output.
