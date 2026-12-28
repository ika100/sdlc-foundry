# Design — 252 The release does not wait for its follow-up PRs

## Decisions

- One detached `cplat pr wait <url> --merge -R <repo>` per follow-up PR, started by the driver right after `gh pr create` (option A of the spec). It is the same command the driver runs today, only not awaited, so the merge rules (checks, reruns, "behind main" catch-up, conflict regeneration) stay those of `cplat pr wait` (AC-252.1, A3).
- The waiter runs in the follow-up's worktree `<clone git dir>/cplat-system-release/<version>`, as the awaited call did, and the driver no longer removes that worktree once the waiter started: `cplat pr wait --merge` regenerates a conflict only in a checkout of the PR branch, and its cleanup must not switch the clone's own checkout. The next follow-up of the same clone removes the leftover worktrees first; AC-252.5 makes sure no waiter of that clone still needs one.
- Nobody records the outcome: the waiter is the plain `cplat pr wait`, and every reader derives the state from GitHub (`gh pr view`), the waiter's pid and its log. A merged state is therefore never shown from the driver's record (AC-252.3). The driver's `follow_up_state` key goes away.
- A per-component record file in the user's state directory (keyed by the component repo's slug) next to the driver's progress file, because `cplat next` in the component's own repo (AC-252.4) and the next `cplat system release` (AC-252.5) must find the waiter, and the progress file lives only in the gitops repo and is reset on each start.
- `cplat next` shows a follow-up that did not merge as a new item kind `follow-up` in the `stopped` group. Putting it off (Later) holds back no release or promote item (`nextstate.deferred_stops` leaves it out, as it does `token`), because the story is "go on to prod while the bookkeeping PRs merge".
- No ADR: the waiter is local to `cplat system release`; `/component:release` may adopt it in a later spec (non-goal), which would be the moment to record it as a pattern.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/sysrelease_waiter.py` | start a follow-up's waiter, its record file, the follow-up state from GitHub + pid + log, the open-follow-up guard, the `cplat next` items | new |
| `scripts/cplat/sysrelease_followup.py` | stops at the opened PR (no `cplat pr wait`), keeps the worktree when a PR was opened, removes leftover worktrees first | changed |
| `scripts/cplat/sysrelease_driver.py` | `follow_up` starts the waiter and records it; goes on to `issues` | changed |
| `scripts/cplat/sysrelease_wait.py` | Follow-up PR cell and the `DONE:` head line from `sysrelease_waiter.status` | changed |
| `scripts/cplat/sysrelease.py` | `_plan` skips a component whose previous follow-up PR is open | changed |
| `scripts/cplat/nextstate.py`, `nextquestions.py`, `nextscreen.py` | the `follow-up` item, its question and its screen words | changed |
| `plugins/system/commands/release.md` | the coordinator never waits for or reruns a background follow-up | changed |

## Contract

### `sysrelease_waiter` (new)

```python
DIR = "release-follow-up"
NO_RESULT = "the merge waiter ended without a result"

def record_path(slug: str) -> Path
    # dispatch_state.state_root() / DIR / f"{dispatch_state.slug_dir(slug)}.json"   ("acme/shop-api" -> acme__shop-api.json)

def spawn(argv: list[str], cwd: Path, log: Path) -> int
    # THE SEAM tests replace (looked up on the module at call time). `argv` is logical: ["cplat", "pr", "wait", ...].
    # Popen(detached.refuse_ephemeral([*detached.cplat_cmd(), *argv[1:]]), cwd=cwd, stdin=DEVNULL, stdout=log (append),
    #       stderr=STDOUT, start_new_session=True, env=os.environ minus appship_driver.SCRUBBED) -> its pid. Raises OSError.

def pr_state(url: str) -> str | None
    # SEAM. One `gh pr view <url> --json state,mergedAt` (timeout 30 s): "merged" (mergedAt set or state MERGED),
    # "open", "closed"; None when it cannot be read. (Moves here from sysrelease_wait._pr_state.)

def alive(pid: int | None) -> bool
    # SEAM. appship_proc.alive(pid, marker="pr wait")

def start(gitops: Path, entry: dict, url: str, worktree: Path) -> dict
    # log = headless.log_dir(gitops) / f"{%Y-%m-%d_%H%M%S}-follow-up-{entry['name']}-{entry['version']}.log"
    # pid = spawn(["cplat", "pr", "wait", url, "--merge", "-R", entry["repo"]], worktree, log)
    # writes the record (below) to record_path(entry["repo"]) atomically and returns it. OSError from spawn propagates.

def load(slug: str) -> dict | None            # the record of one component repo, None when missing or unreadable

def last_result(log: str | None) -> str
    # the last line of the log that matches ^[A-Z][A-Z ]*: (RED:, NOT RUN:, ERROR:, TIMEOUT:, ...), else its last
    # non-empty line, else NO_RESULT (also for a missing or unreadable log). Stripped, at most 200 characters.

def status(url: str, pid: int | None, log: str | None) -> dict
    # {"state": "merged" | "merging" | "not-merged" | "unknown", "reason": str | None}, decided in this order:
    #   pr_state(url) == "merged"                -> merged
    #   alive(pid)                               -> merging          (also when pr_state is None)
    #   pr_state(url) in ("open", "closed")      -> not-merged, reason last_result(log)
    #   pr_state(url) is None                    -> unknown
    # Exactly one pr_state call per status call.

def open_follow_up(slug: str) -> dict | None
    # The record of `slug` when its PR is still open: pr_state == "open", or pr_state is None and alive(pid).
    # None without a record, or when the PR is merged or closed.

def next_items(slug: str) -> list[dict]
    # The records of `slug` itself and every record whose "gitops" equals `slug`; one item per record whose
    # status is "not-merged" (merged, merging and unknown give none). Item below.
```

Record file `record_path(<component repo slug>)`, written only by `start`, replaced by the next `start` of that component:

```json
{"repo": "acme/shop-api", "component": "shop-api", "version": "v0.4.0", "url": "https://github.com/acme/shop-api/pull/6",
 "pid": 51234, "log": "/Users/x/.cache/sdlc-foundry/headless/shop-gitops/2026-12-12_093225-follow-up-shop-api-v0.4.0.log",
 "worktree": "/path/to/clone/.git/cplat-system-release/v0.4.0", "gitops": "acme/shop-gitops", "started": "2026-12-12T09:32:25"}
```

`gitops` is `dispatch_state.slug_of(gitops)`.

### Driver (AC-252.1, AC-252.6)

`sysrelease_followup.write(run, entry, accepted=None, today=None) -> (url | None, error | None)` keeps its signature. Changes:

1. First, for every directory under `<git dir>/cplat-system-release/`: `git worktree remove --force <dir>` (through `run`, cwd the clone, result ignored), then `git worktree prune`.
2. Steps up to `gh pr create` as today. It no longer runs `cplat pr wait`.
3. Returns `(url, None)` once `gh pr create` printed a URL, and then leaves the worktree in place. On any error (`url` None or an error line) it removes the worktree in its `finally`, as today.
4. `sysrelease_followup.worktree(entry) -> Path`: the worktree path it uses (`<git dir>/cplat-system-release/<version>`).

`Release.follow_up()`:

```text
step = begin("follow-up"); url, err = write(...)
err (PR not opened, or opened but `write` failed after it)  -> end(step); Stop("follow-up", f"follow-up PR {url or 'not opened'}: {err}")   # as today
try: rec = sysrelease_waiter.start(drv.gitops, entry, url, sysrelease_followup.worktree(entry))
except OSError as e: run(step, ["git", "worktree", "remove", "--force", <worktree>], clone); end(step)
                     Stop("follow-up", f"follow-up PR {url}: cannot start its merge waiter: {e}")
end(step); result.update(follow_up=url, follow_up_pid=rec["pid"], follow_up_log=rec["log"])
-> the `issues` step runs at once (A1)
```

The step's `cmds` list the waiter's logical argv as its last entry (it is a command of the step, though not awaited), so the run log shows it. Result keys of a component in the progress file: `version, commit, tag_job, follow_up, follow_up_pid, follow_up_log, issues` (`follow_up_state` is no longer written; a reader ignores it in an old file).

### `cplat system release wait` (AC-252.2, AC-252.3)

The Follow-up PR cell, from `status(result.follow_up, result.follow_up_pid, result.follow_up_log)` (`#<n>` is the PR number from `/pull/<n>`, else the URL; `|` becomes `/`):

| state | cell |
|---|---|
| merged | `#6 merged` |
| merging | `#6 merging (log <follow_up_log>)` |
| not-merged | `#6 not merged: <reason> <url>` |
| unknown | `#6 state unknown <url>` |
| no follow_up | `-` |

`DONE:` head line: `DONE: system <s> released <n> component(s), skipped <k>` followed by `; <m> follow-up PR(s) merge in the background` when `m` ≥ 1, where `m` is the number of table rows whose state is `merging`. Without one the line is as today. `STOPPED:` is unchanged. Each report makes one `pr_state` call per component that has a follow-up URL.

### `cplat system release` start (AC-252.5)

In `_plan`, after the clone check and before `target(clone)`: when `sysrelease_waiter.open_follow_up(repo)` returns a record, the line is `skip <c>: follow-up PR <url> of <version> is not merged yet` and the component lands in `skipped` with that reason.

### `cplat next` (AC-252.4)

`nextstate._collect` reads `sysrelease_waiter.next_items(slug)` as one more source (name `github`, kinds `["follow-up"]`, its own `_Task`), in the gitops-app repo and in a component repo alike. Item:

```python
{"id": f"follow-up:{repo}:{version}", "kind": "follow-up", "stage": "Release", "group": "stopped",
 "object": needs._obj("pr", repo, component=component, version=version, url=url),
 "since": started, "what": f"release follow-up {url}", "reason": f"not merged: {reason}",
 "command": f"cplat pr wait {url} --merge -R {repo}", "cwd_repo": repo, "consequence": None, "way_back": None}
```

- `nextstate`: `GROUP_OF["follow-up"] = "stopped"`, `"follow-up"` in `KINDS` (after `deploy`); `deferred_stops` leaves out kind `follow-up` as it leaves out `token`.
- `nextquestions._stopped`: kind `follow-up` → question id = item id, header `Follow-up`, text `f"{what} {reason}. Try again?"` (reads `release follow-up <url> not merged: <reason>. Try again?`), options: `try-again` "Try again" with `steps: [item["command"]]`, then "Show details", then "Later". `actions(item)` → `[{"what": "merge", "target": f"follow-up PR {url}", "undo": None}]`.
- `nextscreen`: `_ALSO["follow-up"] = ("release follow-up not merged", "release follow-ups not merged")`, `_KIND_STAGE["follow-up"] = "Release"`. The stopped block shows it like a `deploy` item: `! release follow-up <url>` and `What happened: not merged: <reason>`.

### `/system:release` (AC-252.7)

The prompt keeps `DONE:` → print the result → hand over with `cplat next --json`. Its existing rule R3 also names `cplat pr wait` for a follow-up PR, because the background waiter is the actor that merges it and a second one would race it. The prompt does not grow (rule 6 of `docs/rules/README.md`).
