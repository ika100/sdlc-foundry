"""Spec 167: everything that happens to one dispatcher unit and the GitHub writes it makes (design.md "Units").

  start(repo, slug, cand, mode, slot, policy) -> Start   claim, worktree, unit file, run record, detached headless process
  adopt(repo, slug) -> [unit]                              the unit files of the repo's dispatcher worktrees that are not ended
  observe(repo, slug, unit) -> Obs                         what the unit's process, result file and PR say (the design's table)
  advance(repo, slug, unit, policy) -> Step                observe, then act: land, finish, escalate, restart, stuck
  land(repo, slug, unit_id) -> int                         the hidden `cplat dispatch land <unit>` verb: wait for CI and merge
  run_task(repo, slug, unit_id) -> int                     the hidden `cplat dispatch task <unit>` verb: run a filler task's command (spec 210)
  pause_flags / clear_flags / resume_paused                steering (AC-167.11)
  close_stale(repo, slug, number, evidence, why)           the premise check found the issue resolved on main (AC-167.4)
  cleanup(repo, slug, read_at)                             remove the worktrees of done units once a newer snapshot has seen them

Every step is written to the unit file (in the unit worktree's git dir, under a lock) before the next one is taken, and a step that
GitHub already shows (a claim for the same branch) is not made twice, so a killed dispatcher that starts again repeats nothing
(AC-167.9). The functions return the action lines `cplat dispatch start` prints. `book` of the daily budget runs before a unit is
finished and before its worktree goes, so its last tokens are counted. `alive`, `spawn`, `spawn_land` and `gh` are the seams tests replace.

The filler kinds `task` and `draft` (spec 210) have no claim and no branch of their own: each runs in a detached worktree at `origin/main`,
is never landed, and ends `done` or `escalated` (a `draft` is done once its branch has an open pull request, which is left alone).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import claim
import core
import dispatch_backlog
import dispatch_budget
import dispatch_claims
import dispatch_isolation
import dispatch_notify
import dispatch_platform
import dispatch_policy
import dispatch_state as ds
import gitlock
import land_merge
import merge_lock
import pr as prmod
import runs
import ship
import spec as specmod
import triage_task
from core import PlatformError

from escalation_noise import clean
from detached import CPLAT, UV_SCRIPT, cplat_cmd, ephemeral, refuse_ephemeral, restart_cmd  # noqa: F401  (#1148: shared by every detach)

MAX_STARTS = 2                      # a unit whose process ended unfinished is started once more; a second end is stuck
ENDED = ("done", "escalated", "stuck")
LAND_TIMEOUT = 7200
LAND_INTERVAL = 20
NEEDS_DECISION = "needs-decision"
STALE_LABEL = "stale-premise"
STALE_MARK = "<!-- cplat-dispatch-stale -->"
ESCALATION_MARK = "<!-- cplat-dispatch-escalation -->"
STASH_MESSAGE = "cplat dispatch: before restart"
EXCERPT = 300
NOTHING_TO_DO = re.compile(r"already\s+`?(done|merged|shipped|landed)|nothing (left )?to (do|write|approve)|(landed|merged) in #\d+", re.I)
FILLER = ("task", "draft")          # the unit kinds of the filler queue: no claim, no branch, never landed
TASK_MINUTES = 240
RETRO_KEY = re.compile(r"^retro-(\d+)-\d+$")
ANSWER_ENV = ("CPLAT_SHIP_ANSWER", "CPLAT_SHIP_ANSWER_FROM")
ANSWER_FROM = "person (cplat dispatch answer)"


# ---------------- results ----------------

@dataclass
class Start:
    unit: dict | None = None
    held: str | None = None              # `claimed` when the claim was refused (nothing was left behind)
    detail: str | None = None
    declined: bool = False
    lines: list[str] = field(default_factory=list)


@dataclass
class Step:
    lines: list[str] = field(default_factory=list)
    needs: list[dict] = field(default_factory=list)      # new `stuck` needs (the cycle passes them to `dispatch_notify.write_needs`)


@dataclass
class Obs:
    """`running`, `landing`, `paused`, `ended` (nothing to do), or what to do: `land`, `restart-land`, `done`, `escalate`,
    `restart`, `stuck`."""
    state: str
    reason: str | None = None
    cause: str | None = None
    pr: str | None = None
    run: str | None = None
    event: str = "escalated"


# ---------------- seams ----------------

def gh(args: list[str], *, cwd: Path | str) -> str | None:   # tests replace this
    """The output of a `gh` call; None when it failed or `gh` is not there."""
    try:
        p = core.run(["gh", *args], cwd=cwd, check=False)
    except PlatformError:
        return None
    return p.stdout if p.returncode == 0 else None


GIT_WRITES = frozenset({"commit", "add", "merge", "rebase", "reset", "checkout", "switch", "cherry-pick", "rm", "mv", "pull"})


def git(args: list[str], *, cwd: Path | str, check: bool = True) -> str:
    """Run git (`core.run` removes a stale empty `index.lock` and runs once more, #1155)."""
    if args and args[0] in GIT_WRITES:    # a lock a killed command left must not stop the write (#1605)
        gitlock.clear(cwd, "before a git write")
    p = core.run(["git", *args], cwd=cwd, check=False)
    if p.returncode != 0 and check:
        detail = " | ".join(x.strip() for x in ((p.stderr or ""), (p.stdout or "")) if x.strip())
        raise PlatformError(f"`git {' '.join(args[:4])}` failed (exit {p.returncode}): {detail}")
    return p.stdout.strip()


def alive(pid: int | None) -> bool:
    """True while the process runs (a finished child of this process is reaped, so it does not count). A reused pid that runs something
    else is not ours: its command must name `headless` (or the executable of `$CPLAT_DISPATCH_HEADLESS`), `dispatch land` or `dispatch task`."""
    if not pid:
        return False
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done == pid:
            return False
    except ChildProcessError:
        pass
    except OSError:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False)
    if out.returncode != 0 or not out.stdout.strip():
        return False
    exe = os.path.basename(os.environ.get("CPLAT_DISPATCH_HEADLESS") or "")
    return "headless" in out.stdout or "dispatch land" in out.stdout or "dispatch task" in out.stdout or bool(exe and exe in out.stdout)


def _detach(cmd: list[str], cwd: Path | str, env: dict[str, str], log: Path) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        p = subprocess.Popen(refuse_ephemeral(cmd), cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    return p.pid


def headless_cmd(unit: dict, policy) -> list[str]:
    """`cplat headless --repo <worktree> [--budget K=V …] [--parallel 3|1 (ship)] "<prompt>"`; `$CPLAT_DISPATCH_HEADLESS` replaces
    `cplat headless` (the seam of the fake headless)."""
    exe = os.environ.get("CPLAT_DISPATCH_HEADLESS")
    cmd = [exe] if exe else [*cplat_cmd(), "headless"]
    guard = policy.values["guard"]
    cmd += ["--repo", str(unit["worktree"]), *dispatch_policy.budget_args(policy),
            "--loop-guard", f"{guard['loop_calls']}/{guard['loop_minutes']}"]
    if unit["kind"] == "ship":
        cmd += ["--parallel", "3" if unit.get("mode") == "team" else "1", f"/component:ship {unit['spec']}"]
    elif unit["kind"] == "draft":
        cmd.append(str(unit["request"]))
    else:
        cmd.append(f"/component:fix {unit.get('task') or unit['item']}")
    return cmd


def task_cmd(unit: dict, repo: Path | str) -> list[str]:
    """`cplat dispatch task <unit> --repo <repo>`: the process of a filler task (no headless session)."""
    return [*cplat_cmd(), "dispatch", "task", unit["unit"], "--repo", str(repo)]


def _can_write(slug: str, repo: Path) -> Callable[[str], bool]:
    """Write access of a login (`admin`/`write` permission, or `admin`/`maintain`/`write` role); a failed call is no access."""
    cache: dict[str, bool] = {}

    def check(login: str) -> bool:
        if login not in cache:
            try:
                data = json.loads(gh(["api", f"repos/{slug}/collaborators/{login}/permission"], cwd=repo) or "{}")
            except ValueError:
                data = {}
            data = data if isinstance(data, dict) else {}
            cache[login] = any(data.get(k) in ("admin", "maintain", "write") for k in ("permission", "role_name"))
        return cache[login]
    return check


def _fix_task(repo: Path, slug: str, number: int | None) -> str | None:
    """The task of a fix unit from the issue's writer `Triage:` comment (AC-176.9); None keeps `/component:fix #N`."""
    try:
        issue = json.loads(gh(["issue", "view", str(number), "--json", "number,title,body,comments"], cwd=repo) or "null")
    except ValueError:
        return None
    if not isinstance(issue, dict):
        return None
    return triage_task.task_for(issue, _can_write(slug, repo), _reopened(repo, slug, number))


def _reopened(repo: Path, slug: str, number: int | None) -> dict | None:
    """`{closed_at, fix}` of the last close of an open issue that was closed before (it was reopened); None when it never was (#1311)."""
    try:
        events = json.loads(gh(["api", f"repos/{slug}/issues/{number}/events", "--paginate"], cwd=repo) or "[]")
    except ValueError:
        return None
    closed = [e for e in events if isinstance(e, dict) and e.get("event") == "closed"] if isinstance(events, list) else []
    if not closed:
        return None
    last = max(closed, key=lambda e: e.get("created_at") or "")
    sha = str(last.get("commit_id") or "")[:10]
    return {"closed_at": last.get("created_at") or "", "fix": f"commit {sha}" if sha else None}


def _changelog_only(repo: Path, url: str) -> bool:
    """True when the pull request changes nothing but `docs/changelog.d/` fragments: it fixes nothing (#1311)."""
    try:
        data = json.loads(gh(["pr", "view", url, "--json", "files"], cwd=repo) or "{}")
    except ValueError:
        return False
    files = data.get("files") if isinstance(data, dict) else None
    paths = [str(f.get("path") or "") for f in files or [] if isinstance(f, dict)]
    return bool(paths) and all(p.startswith("docs/changelog.d/") for p in paths)


def stop_answer(prev: dict | None) -> str | None:
    """#1505: the person's answer (`cplat dispatch answer`) to the stop of the unit before this start, in question order."""
    if not prev or prev.get("kind") != "ship" or prev.get("status") != "escalated":
        return None
    answers = prev.get("answers") if isinstance(prev.get("answers"), dict) else {}
    keys = sorted(answers, key=lambda k: (not str(k).isdigit(), int(k) if str(k).isdigit() else 0, str(k)))
    texts = [f"{str(answers[k]).strip()} ({k})" if "/" in str(k) or "." in str(k) else str(answers[k]).strip()
             for k in keys if str(answers[k]).strip()]   # spec 275: a file-keyed answer carries its file
    return "; ".join(texts) or None


def spawn(unit: dict, policy) -> int:   # tests replace this
    """Start the unit's headless process detached, in its worktree, under the unit's run record. Returns its pid. Raises OSError."""
    wt = unit["worktree"]
    with contextlib.suppress(OSError):
        ds.result_path(wt).unlink()          # a result of an earlier start never speaks for this one
    env = {k: v for k, v in os.environ.items() if k not in ANSWER_ENV}   # #1505: only the unit's own answer, never an inherited one
    env.update({"CPLAT_DISPATCH_UNIT": unit["unit"], "CPLAT_DISPATCH_RESULT": str(ds.result_path(wt))})
    if unit.get("run_id"):
        env["CPLAT_RUN_PARENT"] = unit["run_id"]       # readiness counts the unit's own runs by the parent chain
    if unit.get("answer"):                             # #1505: the resumed ship records it for `spec test-diff --defer`
        env.update({"CPLAT_SHIP_ANSWER": str(unit["answer"]), "CPLAT_SHIP_ANSWER_FROM": ANSWER_FROM})
    env = dispatch_isolation.unit_env(wt, env)         # spec 270: its own TMPDIR, no automatic gc
    cmd = task_cmd(unit, unit.get("repo") or wt) if unit["kind"] == "task" else headless_cmd(unit, policy)
    return _detach(cmd, wt, _app_env(Path(wt), unit, env), Path(unit["log"]))


def _app_env(repo: Path, unit: dict, env: dict[str, str]) -> dict[str, str]:
    """Spec 242: the unit's env with the GitHub App's token plumbing when its owner's key is stored on this host."""
    import dispatch_app
    found = core.origin_remote(repo)
    return dispatch_app.unit_env(repo, found[1], unit, env) if found else env


def spawn_land(repo: Path, unit: dict) -> int:   # tests replace this
    """Start `cplat dispatch land <unit>` detached. Returns its pid. Raises OSError."""
    env = {**os.environ}
    if unit.get("run_id"):
        env["CPLAT_RUN_PARENT"] = unit["run_id"]
    env = dispatch_isolation.unit_env(unit.get("worktree") or repo, env)
    env = _app_env(repo, unit, env)
    cmd = [*cplat_cmd(), "dispatch", "land", unit["unit"], "--repo", str(repo)]
    return _detach(cmd, repo, env, Path(unit["log"]))


# ---------------- the unit file ----------------

def update_unit(worktree: Path | str, fn: Callable[[dict], object]) -> dict:
    """Read-modify-write of the unit file under a lock (the dispatcher and its land process both write it)."""
    gd = ds.unit_git_dir(worktree)
    with ds._flock(gd / "cplat-dispatch-unit.lock"):
        unit = ds.read_unit(worktree) or {}
        out = fn(unit)
        if isinstance(out, dict):
            unit = out
        ds.write_unit(worktree, unit)
        return unit


def _one_line(text: object, limit: int = EXCERPT) -> str:
    return " ".join(str(text or "").split())[:limit]


def _log_of(unit: dict) -> str:
    return str(unit.get("log") or "")


def _issues_of(unit: dict) -> list[int]:
    """The issues the unit claims: a fix unit its issue, a ship unit the issues its spec tracks."""
    if unit.get("kind") == "fix":
        return [int(str(unit["item"]).lstrip("#"))]
    if unit.get("kind") in FILLER:
        return []
    return [int(n) for n in unit.get("tracks") or []]


def _open_issues(repo: Path, numbers: list[int]) -> list[int]:
    out = []
    for n in numbers:
        try:
            state = json.loads(gh(["issue", "view", str(n), "--json", "state"], cwd=repo) or "{}").get("state")
        except ValueError:
            state = None
        if state in (None, "OPEN"):         # GitHub not answering: treat as open (the writes are best effort)
            out.append(n)
    return out


def _branch_of(kind: str, number: int | None, spec_id: str | None) -> str:
    return f"fix/issue-{number}" if kind == "fix" else f"feature/{spec_id}"


def _ensure_label(repo: Path, name: str, color: str, description: str) -> None:
    gh(["label", "create", name, "--color", color, "--description", description], cwd=repo)


def _pr_number(url: str | None) -> int | None:
    tail = str(url or "").rstrip("/").rsplit("/", 1)[-1]
    return int(tail) if tail.isdigit() else None


def _book(slug: str) -> dispatch_budget.Usage:
    """Book the growth of every unit's tokens (call before a unit is finished or a worktree removed)."""
    return dispatch_budget.book(slug, ds.all_units(slug))


# ---------------- start ----------------

def _registered(repo: Path, path: Path) -> bool:
    out = git(["worktree", "list", "--porcelain"], cwd=repo, check=False)
    return any(line == f"worktree {path}" or line == f"worktree {path.resolve()}" for line in out.splitlines())


def _ref_exists(repo: Path, ref: str) -> bool:
    return core.run(["git", "rev-parse", "--verify", "-q", ref], cwd=repo, check=False).returncode == 0


def _merged_branch(repo: Path, ref: str, branch: str) -> bool:
    """#1292: `ref` (a branch tip) adds nothing to `origin/main`: it is contained in it, every commit is on it by content, or a merged
    pull request had exactly this tip as its head (a squash merge leaves the branch and its commits behind). Such a branch is not work in
    progress."""
    if core.run(["git", "merge-base", "--is-ancestor", ref, "origin/main"], cwd=repo, check=False).returncode == 0:
        return True
    cherry = git(["cherry", "origin/main", ref], cwd=repo, check=False)
    if not any(line.startswith("+") for line in cherry.splitlines()):
        return True
    pr = unit_pr(repo, branch)
    return bool(pr and pr.get("state") == "MERGED" and pr.get("headRefOid") == git(["rev-parse", ref], cwd=repo, check=False))


def _drop_merged_fix_branch(repo: Path, branch: str) -> None:
    """A fix branch of an earlier, merged attempt (a reopened issue) is deleted, locally and on the remote, so the new unit starts at
    `origin/main` and its PR holds only the new attempt."""
    git(["fetch", "-q", "origin", "main", branch], cwd=repo, check=False)
    if _ref_exists(repo, f"refs/heads/{branch}") and _merged_branch(repo, f"refs/heads/{branch}", branch):
        git(["branch", "-D", branch], cwd=repo, check=False)
    if _ref_exists(repo, f"refs/remotes/origin/{branch}") and _merged_branch(repo, f"refs/remotes/origin/{branch}", branch):
        git(["push", "-q", "origin", "--delete", branch], cwd=repo, check=False)
        git(["update-ref", "-d", f"refs/remotes/origin/{branch}"], cwd=repo, check=False)


def _worktree(repo: Path, slug: str, cand, branch: str) -> tuple[Path, bool]:
    """The unit's worktree on its branch: an existing one is reused, a new one starts from the draft's PR branch, the remote branch
    of the unit, else `origin/main`; a fix branch whose work is already merged is dropped first (#1292). Returns (path, created)."""
    path = ds.worktree_path(slug, cand.key)
    if path.is_dir() and _registered(repo, path):
        return path, False
    git(["worktree", "prune"], cwd=repo, check=False)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    if cand.kind == "fix":
        _drop_merged_fix_branch(repo, branch)
    if _ref_exists(repo, f"refs/heads/{branch}"):
        git(["worktree", "add", str(path), branch], cwd=repo)
        return path, False
    base = "origin/main"
    draft = (cand.pr or {}).get("head") if cand.kind == "ship" else None
    for head in [h for h in (branch, draft) if h]:
        git(["fetch", "-q", "origin", head], cwd=repo, check=False)
        if _ref_exists(repo, f"refs/remotes/origin/{head}"):
            base = f"origin/{head}"
            break
    git(["worktree", "add", "-b", branch, str(path), base], cwd=repo)
    return path, True


def _detached_worktree(repo: Path, slug: str, cand) -> Path:
    """A filler unit's worktree: detached at `origin/main` (an existing one is reused)."""
    path = ds.worktree_path(slug, cand.key)
    if path.is_dir() and _registered(repo, path):
        return path
    git(["worktree", "prune"], cwd=repo, check=False)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    git(["worktree", "add", "--detach", str(path), "origin/main"], cwd=repo)
    return path


def sync_branch(unit: dict) -> str | None:
    """#1101: fast-forward the unit's worktree branch to `origin/<branch>` when it is behind and the tree is clean, so a restart or land
    never works on a commit the remote has moved past. Returns a note when it moved; None when nothing to do (up to date, ahead,
    diverged, dirty, no remote branch): a diverged branch is left for the run to report."""
    wt, branch = unit.get("worktree"), unit.get("branch")
    if not wt or not branch or unit.get("kind") in FILLER:
        return None
    git(["fetch", "-q", "origin", branch], cwd=wt, check=False)
    remote = f"refs/remotes/origin/{branch}"
    if not _ref_exists(Path(wt), remote) or git(["status", "--porcelain"], cwd=wt, check=False):
        return None
    if core.run(["git", "merge-base", "--is-ancestor", "HEAD", remote], cwd=wt, check=False).returncode != 0:
        return None
    if git(["rev-parse", "HEAD"], cwd=wt, check=False) == git(["rev-parse", remote], cwd=wt, check=False):
        return None
    if core.run(["git", "merge", "--ff-only", "-q", remote], cwd=wt, check=False).returncode != 0:
        return None
    return f"fast-forwarded {unit['unit']} to origin/{branch}"


def _discard(repo: Path, path: Path, branch: str, created: bool) -> None:
    git(["worktree", "remove", "--force", str(path)], cwd=repo, check=False)
    if created:
        git(["branch", "-D", branch], cwd=repo, check=False)


def _self_approve(path: Path, spec_id: str) -> bool:
    """Approve the draft in the unit's worktree (`approved by cplat dispatch` in its changelog) and commit it signed off.
    False when the spec is no draft any more (a restart finds it approved)."""
    sp = specmod.find(path, spec_id)
    if sp.status != "draft":
        return False
    specmod.approve(sp, specmod.repo_shape(path), by=claim.DISPATCH)
    git(["add", "--", f"docs/specs/{spec_id}"], cwd=path)
    git([*core.git_identity(path), "commit", "-q", "-s", "-m", f"docs(spec): approve {spec_id} ({claim.DISPATCH})"], cwd=path)
    return True


def _claim(repo: Path, numbers: list[int], branch: str) -> list[int]:
    """Claim each issue for the branch; returns the issues newly claimed. Raises PlatformError when another branch holds one (the
    ones claimed before are released again: nothing is left behind)."""
    fresh: list[int] = []
    try:
        for n in numbers:
            notes = claim.claim(repo, [n], branch, what=claim.DISPATCH)
            if any("claimed for" in note for note in notes):
                fresh.append(n)
    except PlatformError:
        if fresh:
            claim.release(repo, fresh, "not started: another issue of the item is claimed elsewhere (cplat dispatch)")
        raise
    return fresh


def merged_on_main(repo: Path, cand) -> str | None:
    """#1078: for a ship candidate, the note when `origin/main` (fetched now) already has its spec as `done`: another session shipped it
    after the snapshot was read. None when it is not done or main cannot be read (the start goes on)."""
    if cand.kind != "ship" or not cand.spec_id:
        return None
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=repo, capture_output=True, check=False)
    p = subprocess.run(["git", "show", f"origin/main:docs/specs/{cand.spec_id}/spec.md"], cwd=repo, capture_output=True, text=True, check=False)
    rec = dispatch_backlog._spec_record(cand.spec_id, p.stdout, None) if p.returncode == 0 else None
    if rec and rec["status"] == "done":
        return f"{cand.item} is already done on main"
    return None


def start(repo: Path, slug: str, cand, mode: str, slot: int, policy, *, filler: bool = False) -> Start:
    """Design steps 1 to 4 for a ready candidate (`dispatch_backlog.Candidate`). A refused claim returns `held == "claimed"`. A `task` or
    `draft` candidate (the filler queue) takes no claim and no branch; `filler` marks the start line of a filler start of any kind."""
    repo = Path(repo)
    kind = cand.kind
    filler = filler or kind in FILLER
    branch = None if kind in FILLER else _branch_of(kind, cand.number, cand.spec_id)
    mode = "single" if kind == "fix" or kind in FILLER else mode
    if note := merged_on_main(repo, cand):
        ds.resume_item(slug, cand.key)                      # a hold of an earlier unit clears itself
        return Start(lines=[f"not started: {note}"])
    numbers = [] if kind in FILLER else [cand.number] if kind == "fix" else [int(n) for n in cand.tracks]
    with dispatch_claims.start_lock(slug):
        if remote := dispatch_claims.live_key(slug, cand.key):
            return Start(held="claimed", detail=f"remote: {remote}")
        try:
            fresh = _claim(repo, numbers, branch)
        except PlatformError as e:
            return Start(held="claimed", detail=str(e).splitlines()[0])
    lines: list[str] = dispatch_platform.advance(repo)
    try:
        if kind in FILLER:
            path, created = _detached_worktree(repo, slug, cand), False
        else:
            path, created = _worktree(repo, slug, cand, branch)
        if kind == "ship" and cand.status == "draft" and _self_approve(path, cand.spec_id):
            lines.append(f"approved {cand.item} ({claim.DISPATCH})")
    except PlatformError as e:
        if fresh:
            claim.release(repo, fresh, "not started: the worktree could not be made (cplat dispatch)")
        return Start(held="claimed", detail=str(e).splitlines()[0])
    answer = None if created or kind != "ship" else stop_answer(ds.read_unit(path))
    unit_id = ds.next_unit(slug, cand.key)
    run_id = runs.start("dispatch", repo=slug, spec=cand.spec_id)
    if kind == "fix":
        runs.set_section(run_id, "issue", {"repo": slug, "number": cand.number, "url": f"{core.web_url(slug, repo)}/issues/{cand.number}"})
    runs.set_section(run_id, "dispatch", {"unit": unit_id, "kind": kind, "mode": mode, "branch": branch})
    draft_pr = (cand.pr or {}).get("number") if cand.pr and cand.pr.get("head") != branch else None
    unit = {"unit": unit_id, "item": cand.item, "key": cand.key, "kind": kind, "mode": mode, "branch": branch, "worktree": str(path),
            "slot": slot, "pid": None, "land_pid": None, "log": str(ds.log_path(slug, unit_id)), "starts": 1, "run_id": run_id,
            "status": "starting", "pr": None, "started_at": ds.stamp(), "ended_at": None, "reason": None, "tokens": None,
            "spec": cand.spec_id, "tracks": list(cand.tracks), "draft_pr": draft_pr, "title": cand.title}
    if answer:
        unit["answer"] = answer
    if kind in FILLER:
        unit.update(repo=str(repo), tracks=[])
    if kind == "task":
        unit["command"] = cand.text
    elif kind == "draft":
        unit.update(retro_issue=int(m.group(1)) if (m := RETRO_KEY.match(cand.key)) else None, request=cand.text)
    if kind == "fix" and (task := _fix_task(repo, slug, cand.number)):
        unit["task"] = task
    ds.write_unit(path, unit)
    ds.unpin(slug, cand.key)
    try:
        pid = spawn(unit, policy)
    except OSError as e:
        step = escalate(repo, slug, unit, f"the headless process could not be started: {e}", "environment")
        return Start(unit=ds.read_unit(path), lines=[*lines, *step.lines])
    unit = update_unit(path, lambda u: u.update(pid=pid, status="running"))
    ds.events_add(slug, "started", unit_id, cand.item)
    if kind in FILLER:
        shown = str(cand.text).split("\n", 1)[0]
    else:
        parts = headless_cmd(unit, policy)
        parts[-1] = parts[-1].split("\n", 1)[0]       # the reporter's text never reaches the dispatcher's own output
        shown = shlex.join(parts)
    lines.append(f"started {unit_id} ({kind}, {mode}, slot {slot}){' (filler)' if filler else ''}: {shown}  log: {unit['log']}")
    return Start(unit=unit, lines=lines)


# ---------------- observe ----------------

def _ship_state(worktree: str) -> dict | None:
    try:
        return ship.load_state(Path(worktree))
    except (PlatformError, OSError):
        return None


def is_landing(unit: dict) -> bool:
    """A unit that only waits for or holds the merge lock: a fix unit in `landing`, a ship unit in its land phase (#1033)."""
    if unit.get("status") == "landing":
        return True
    wt = unit.get("worktree")
    return bool(unit.get("kind") == "ship" and unit.get("status") not in ENDED and wt and (_ship_state(wt) or {}).get("phase") == "land")


def occupied(running: list[dict], total: int) -> int:
    """The slots `running` takes: every unit but the landing ones, plus the landing ones beyond `total` (the queue stays bounded)."""
    landing = sum(1 for u in running if is_landing(u))
    return len(running) - landing + max(0, landing - total)


def unit_pr(repo: Path, branch: str) -> dict | None:
    """The unit branch's pull request `{number, url, state, headRefOid}`: the open one, else the newest."""
    try:
        rows = json.loads(gh(["pr", "list", "--head", branch, "--state", "all", "--limit", "10", "--json", "number,url,state,headRefOid"], cwd=repo) or "[]")
    except ValueError:
        return None
    rows = [r for r in rows if isinstance(r, dict) and r.get("url")]
    return next((r for r in rows if r.get("state") == "OPEN"), None) or max(rows, key=lambda r: r.get("number") or 0, default=None)


def observe(repo: Path, slug: str, unit: dict) -> Obs:
    """The design's table, for one unit that is not ended: what its process, result file, ship state and pull request say."""
    status = unit.get("status")
    if status in ENDED:
        return Obs("ended")
    if status == "paused":
        return Obs("paused")
    if status == "landing":
        return _observe_land(unit)
    if alive(unit.get("pid")):
        return Obs("running")
    return _classify(repo, unit)


def dead_escalating(repo: Path | str | None, slug: str, units: list[dict]) -> dict[str, Obs]:
    """#1329: the not-ended units whose process is gone and that `observe` says escalate, by unit name. Read-only: a loop cycle
    still books the escalation; status and the ship-busy hold only stop showing the unit as running. A failing look keeps the unit."""
    out: dict[str, Obs] = {}
    for u in units:
        if u.get("status") in ENDED or alive(u.get("pid")):
            continue
        try:
            obs = observe(Path(repo or u.get("worktree") or "."), slug, u)
        except Exception:  # noqa: BLE001  (status must not break on a unit it cannot judge)
            continue
        if obs.state == "escalate":
            out[str(u.get("unit"))] = obs
    return out


def _observe_land(unit: dict) -> Obs:
    if alive(unit.get("land_pid")):
        return Obs("landing")
    landed, summary = unit.get("landed"), _one_line(unit.get("landed_summary")) or None
    cause = unit.get("landed_cause") or "code"
    if landed == "red" and cause != "code":
        summary = " ".join(str(unit.get("landed_summary") or "").split()) or summary      # a code-scanning reason is kept whole
    if landed == "merged":
        return Obs("done", pr=unit.get("pr"))
    if landed == "red":
        return Obs("escalate", reason=summary or "the checks of the pull request are red", cause=cause, pr=unit.get("pr"), event="red")
    if landed == "back-to-build":
        return Obs("restart-build", reason=summary)
    if landed in ("closed", "merge-failed"):
        return Obs("escalate", reason=summary or f"the pull request could not be merged ({landed})", cause="decision", pr=unit.get("pr"),
                   event="red")
    return Obs("restart-land" if int(unit.get("land_starts") or 0) < MAX_STARTS else "stuck")      # the land process died


def _classify(repo: Path, unit: dict) -> Obs:
    wt = str(unit["worktree"])
    res = ds.read_result(wt)
    if res and res.get("unit") not in (None, unit["unit"]):
        res = None
    ended = res if res and res.get("ended_at") else None
    text = str((ended or {}).get("result") or "")
    said = _one_line((ended or {}).get("message")) or None     # #1107: the session's own last message, when the run only "finished"
    outcome, stop = (ended or {}).get("outcome"), (ended or {}).get("stop_reason")
    if unit["kind"] == "task":
        if outcome == "done":
            return Obs("done")
        if outcome == "escalated":
            return Obs("escalate", reason=f"the filler task ended: {text or 'no message'}", cause="code")
        return Obs("restart")
    if unit["kind"] == "draft":
        if stop == "paused":
            return Obs("paused")
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=wt, check=False)
        pr = unit_pr(repo, branch) if branch.startswith("feature/") else None
        if pr and pr["state"] == "OPEN":
            return Obs("done", pr=pr["url"])
        if ended:
            why = clean(said or _one_line(text) or "no message")
            if NOTHING_TO_DO.search(why):      # #1602: the work is answered already (a done spec, a merged PR): no person must decide
                return Obs("done", reason=clean(f"the draft run found nothing to do: {why}"))
            return Obs("escalate", cause="decision", reason=clean(f"the draft run ended without a pull request: {why}"))
        return Obs("restart")
    if unit["kind"] == "ship":
        st = _ship_state(wt) or {}
        if st.get("phase") == "done" or text.startswith("shipped"):
            return Obs("done")
        if st.get("escalated"):
            return Obs("escalate", reason=str(st["escalated"]), cause=st.get("cause") or "unknown", run=st.get("run_id"))
        if outcome == "escalated":
            return Obs("escalate", reason=text or "the run escalated", cause=(ended or {}).get("cause") or "unknown")
    elif outcome == "escalated":
        return Obs("escalate", reason=text or "the run escalated", cause=(ended or {}).get("cause") or "unknown")
    if stop == "paused":
        return Obs("paused")
    if unit["kind"] == "fix" and outcome == "done":
        pr = unit_pr(repo, unit["branch"])
        if pr and pr["state"] == "MERGED":
            return Obs("done", pr=pr["url"])
        if pr and pr["state"] == "OPEN" and _changelog_only(repo, pr["url"]):
            return Obs("escalate", cause="decision", pr=pr["url"], reason="the fix run changed only a changelog fragment, so it fixed nothing")
        if pr and pr["state"] == "OPEN":
            return Obs("paused") if ds.stop_path(wt).exists() else Obs("land", pr=pr["url"])
        return Obs("escalate", cause="decision", reason=clean(f"the fix run ended without a pull request: {said or _one_line(text) or 'no message'}"))
    return Obs("restart")


# ---------------- acting ----------------

def advance(repo: Path, slug: str, unit: dict, policy, *, land_room: Callable[[], bool] | None = None) -> Step:
    """Observe the unit and take the step its state calls for. `land_room` (#1622) says whether another unit may start landing now;
    a unit that may not waits, with the reason in its unit file."""
    repo = Path(repo)
    obs = observe(repo, slug, unit)
    wt = unit["worktree"]
    if obs.state != "land" and unit.get("land_wait"):
        update_unit(wt, lambda u: u.pop("land_wait", None))
    if obs.state == "paused":
        if unit.get("status") != "paused":
            update_unit(wt, lambda u: u.update(status="paused"))
        return Step()
    if obs.state == "land":
        if land_room is not None and not land_room():
            return Step(_wait_to_land(unit))
        if unit.get("land_wait"):
            update_unit(wt, lambda u: u.pop("land_wait", None))
        return Step(_start_land(repo, unit, obs.pr))
    if obs.state == "restart-land":
        return Step(_start_land(repo, unit, unit.get("pr")))
    if obs.state == "restart-build":      # spec 295: the land re-plan is recorded; the build starts again, not counted, never escalated
        update_unit(wt, lambda u: u.update(status="running", landed=None, landed_cause=None, landed_summary=None, land_pid=None))
        lines = restart(repo, slug, unit, policy, count=False)
        why = str(obs.reason or "").removeprefix("back to build: ")
        return Step([f"{unit['unit']} back to build: {why}", *lines])
    if obs.state == "done":
        return Step(finish_done(repo, slug, unit, obs.pr, reason=obs.reason))
    if obs.state == "escalate":
        return escalate(repo, slug, unit, obs.reason or "the run escalated", obs.cause, run=obs.run, event=obs.event, pr=obs.pr)
    if obs.state == "stuck" or (obs.state == "restart" and int(unit.get("starts") or 1) >= MAX_STARTS):
        return make_stuck(repo, slug, unit)
    if obs.state == "restart":
        return Step(restart(repo, slug, unit, policy))
    return Step()


def _wait_to_land(unit: dict) -> list[str]:
    """#1622: the landing units fill `slots`; this unit waits (its reason shows in `status`)."""
    first = not unit.get("land_wait")
    reason = "waits to land: every slot already has a unit landing"
    update_unit(unit["worktree"], lambda u: u.update(land_wait=reason))
    return [f"{unit['unit']} {reason}"] if first else []


def _start_land(repo: Path, unit: dict, pr: str | None) -> list[str]:
    n = int(unit.get("land_starts") or 0) + 1
    update_unit(unit["worktree"], lambda u: u.update(status="landing", pr=pr, landed=None, landed_cause=None, landed_summary=None, land_starts=n))
    sync_branch(unit)
    try:
        pid = spawn_land(repo, {**unit, "pr": pr})
    except OSError as e:
        update_unit(unit["worktree"], lambda u: u.update(land_pid=None, landed="merge-failed", landed_summary=f"the land process could not be started: {e}"))
        return []
    update_unit(unit["worktree"], lambda u: u.update(land_pid=pid))
    return [f"landing {unit['unit']}: {pr}"]


def red_reason(lines: list[str]) -> str | None:
    """#1107: the first red check's name and the first line of its failure summary (a gate such as `ci-success` only after the others)."""
    heads = [i for i, ln in enumerate(lines) if ln.startswith("== check: ")]
    if not heads:
        return None
    pick = next((i for i in heads if not lines[i].split("== check: ", 1)[1].startswith("ci-success")), heads[0])
    name = lines[pick].split("== check: ", 1)[1].split(" | ", 1)[0].strip()
    nxt = next((j for j in heads if j > pick), len(lines))
    first = next((ln.strip() for ln in lines[pick + 1:nxt] if ln.strip()), "")
    first = first[2:] if first.startswith("- ") else first
    return _one_line(f"check {name} is red: {first}" if first else f"check {name} is red")


def codescan_verdict(wt: Path | str, pr: str) -> tuple[str, str, str] | None:
    """AC-241.2/7: (cause, reason, evidence) when a red land has a red code-scanning check with open alerts (`decision`) or whose alerts
    GitHub refuses to show (`environment`); None otherwise. Nothing is dismissed."""
    import codescan
    import codescan_decide
    wt = Path(wt)
    number = str(pr).rstrip("/").rsplit("/", 1)[-1]
    red = [c for c in ship.checks(wt, number) if c.get("bucket") in ship.FAILED]
    try:
        for c in red:
            tool = codescan.tool_of(wt, c)
            if not tool:
                continue
            slug = core.url_slug(c.get("link")) or merge_lock.slug_of(wt, str(pr))
            alerts = codescan.open_alerts(wt, slug, int(number), tool)
            if alerts:
                return "decision", codescan_decide.decision_reason(alerts, False), codescan_decide.evidence(alerts)
    except codescan.Denied as e:
        return "environment", codescan.denied_reason(e), ""
    return None


def land(repo: Path, slug: str, unit_id: str) -> int:
    """`cplat dispatch land <unit>`: wait for the checks of the unit's pull request and merge it (under the merge lock). The unit file
    gets `landed` (`merged`, `red`, `closed`, `merge-failed`) and the summary. Exit 0 when merged."""
    wt = ds.worktree_path(slug, ds.unit_key(unit_id))
    unit = ds.read_unit(wt)
    if not unit or unit.get("unit") != unit_id or not unit.get("pr"):
        raise PlatformError(f"no unit {unit_id} with a pull request in {wt}", "`cplat dispatch status` lists the units")
    landed, summary, cause, evidence = land_pr(wt, slug, str(unit["pr"]), ship_unit=unit.get("kind") == "ship")
    if cause:
        update_unit(wt, lambda u: u.update(landed="red", landed_cause=cause, landed_summary=summary, landed_evidence=evidence))
        return 1
    update_unit(wt, lambda u: u.update(landed=landed, landed_summary=summary))
    return 0 if landed == "merged" else 3 if landed == "back-to-build" else 1


def _back_to_build(cwd: Path | str, st: dict, pr: str, e: land_merge.Unresolvable) -> tuple[str, list[str]]:
    """Spec 295: a ship unit's conflict that names paths goes back to the build (like `ship land`); a one-session build, a conflict
    without paths and a second land re-plan keep the stop."""
    import land_replan
    if not e.paths or ship.one_session(Path(cwd), st) or int((st.get("land_replan") or {}).get("count") or 0) >= 1:
        return "merge-failed", [str(e)]      # the second conflict: the dispatcher escalates it (`decision`), the ship state stays as it is
    try:
        return "back-to-build", [land_replan.back_to_build(Path(cwd), _ship_state(str(cwd)) or st, pr, list(e.paths))]
    except land_replan.LandStop as stop:
        return "merge-failed", [stop.reason]


def land_pr(cwd: Path | str, slug: str, pr: str, *, ship_unit: bool = False) -> tuple[str, str, str | None, str | None]:
    """Wait for the checks of `pr` and merge it (under the merge lock), printing the log. Returns `(landed, summary, cause, evidence)`:
    `landed` is `merged`, `red`, `closed`, `merge-failed` or (a local ship unit, spec 295) `back-to-build`; `cause` and `evidence`
    are set only by a codescan verdict on a red PR."""
    st = (_ship_state(str(cwd)) or {}) if ship_unit else {}
    mode = land_merge.for_spec(Path(cwd), st.get("spec")) if ship_unit else land_merge.CATCH_UP
    try:
        ok, lines = prmod.wait(cwd, pr, True, LAND_TIMEOUT, LAND_INTERVAL, ship.QUEUE_TIMEOUT, slug, mode=mode)
        landed, lines = ("merged" if ok else "red"), list(lines)
    except prmod.Closed as e:
        landed, lines = "closed", [str(e)]
    except merge_lock.Busy:
        raise
    except land_merge.Unresolvable as e:        # `prmod.wait` re-raises it as a plain Unresolvable: the original is its cause
        orig = e.__cause__ if isinstance(e.__cause__, land_merge.Unresolvable) else e
        if ship_unit and not isinstance(orig, land_merge.SpecDiffers):
            landed, lines = _back_to_build(cwd, st, pr, orig)
        else:
            landed, lines = "merge-failed", [str(e)]
    except (prmod.MergeFailed, merge_lock.Conflict) as e:
        landed, lines = "merge-failed", [str(e)]
    except PlatformError as e:                  # checks that never came or never ended
        landed, lines = "merge-failed", [str(e)]
    full = "\n".join(lines)[-2000:]
    summary = (red_reason(lines) if landed == "red" else None) or full
    print(full, flush=True)
    if landed == "red":
        verdict = codescan_verdict(cwd, pr)
        if verdict:
            cause, reason, evidence = verdict
            return "red", reason, cause, evidence
    return landed, summary, None, None


def run_task(repo: Path, slug: str, unit_id: str) -> int:
    """`cplat dispatch task <unit>`: run the filler task's command (`sh -c`) in the unit's worktree, within `budget.per_unit.minutes`
    (else 240 min), and write the result file the dispatcher reads. Exit 0 when the command did."""
    wt = ds.worktree_path(slug, ds.unit_key(unit_id))
    unit = ds.read_unit(wt)
    if not unit or unit.get("unit") != unit_id or unit.get("kind") != "task":
        raise PlatformError(f"no task unit {unit_id} in {wt}", "`cplat dispatch status` lists the units")
    minutes = ((dispatch_policy.load(repo).values.get("budget") or {}).get("per_unit") or {}).get("minutes")
    limit = minutes if isinstance(minutes, (int, float)) and not isinstance(minutes, bool) and minutes > 0 else TASK_MINUTES
    proc = subprocess.Popen(["sh", "-c", str(unit["command"])], cwd=wt, start_new_session=True)
    try:
        code = proc.wait(timeout=limit * 60)
        outcome, result = ("done" if code == 0 else "escalated"), f"exit {code}"
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        gitlock.clear(wt, "task command killed")
        code, outcome, result = 1, "escalated", f"timed out after {limit:g} min"
    ds.write_json(ds.result_path(wt), {"unit": unit_id, "ended_at": ds.stamp(), "outcome": outcome, "result": result,
                                       "stop_reason": "finished" if outcome == "done" else "escalated", "tokens": 0, "cost_usd": 0.0})
    return 0 if outcome == "done" else code or 1


def _reap_test_runs(unit: dict) -> None:
    """#1622: stop the detached test runs the unit left behind (process groups, temporary folders); its log names each one."""
    import detached_runs
    try:
        lines = detached_runs.reap(unit["worktree"])
    except (OSError, PlatformError):
        return
    if lines and unit.get("log"):
        with contextlib.suppress(OSError), Path(unit["log"]).open("a") as fh:
            fh.writelines(f"cplat dispatch: unit {unit['unit']} ended: {ln}\n" for ln in lines)


def _end(repo: Path, slug: str, unit: dict, status: str, *, reason: str | None = None, cause: str | None = None, run: str | None = None,
         event: str | None = None, pr: str | None = None) -> dict:
    """The common end of a unit: book its tokens, finish its run record, add the history entry, write the unit file, add the event."""
    _book(slug)
    wt = unit.get("worktree")
    if wt:
        _reap_test_runs(unit)
    tokens = dispatch_budget.unit_tokens(unit, ds.read_result(wt)) if wt else unit.get("tokens")
    pr = pr or unit.get("pr")
    ended = ds.stamp()
    fields: dict = {"tokens": tokens}
    if pr:
        fields["pr"] = {"number": _pr_number(pr), "url": pr}
    if status == "done":
        runs.finish(unit.get("run_id"), "done", fields=fields)
    else:
        escalation = {"reason": reason or "", "cause": cause or "unknown"}
        if run:
            escalation["run"] = run         # the escalated ship run this unit served: the needs list shows that run's item
        runs.finish(unit.get("run_id"), "escalated", escalation=escalation, fields=fields)
    ds.history_add(slug, {"unit": unit["unit"], "item": unit["item"], "kind": unit["kind"], "mode": unit.get("mode"), "outcome": status, "pr": pr, "tokens": tokens,
                          "reason": reason, "started_at": unit.get("started_at"), "ended_at": ended, "run_id": unit.get("run_id")})
    if wt:
        ended_unit = update_unit(wt, lambda u: u.update(status=status, ended_at=ended, reason=reason, cause=cause, tokens=tokens, pr=pr))
    else:
        ended_unit = {**unit, "status": status, "ended_at": ended, "reason": reason, "cause": cause, "tokens": tokens, "pr": pr}
    ds.events_add(slug, event or status, unit["unit"], unit["item"], reason, pr)
    return ended_unit


def finish_done(repo: Path, slug: str, unit: dict, pr: str | None = None, reason: str | None = None) -> list[str]:
    """A merged unit: release the claim, finish the run record, add the history entry, free the slot. The worktree stays until
    `cleanup` (a snapshot read before the merge would otherwise show the item as open again with no unit to say it is done)."""
    repo = Path(repo)
    pr = pr or unit.get("pr") or (unit_pr(repo, unit["branch"]) or {}).get("url") if unit.get("branch") else pr
    numbers = _issues_of(unit)
    if numbers:
        claim.release(repo, numbers, f"done in {pr} (cplat dispatch)")
    done = _end(repo, slug, unit, "done", pr=pr, reason=reason)
    _draft_ended(repo, slug, done)
    if unit.get("draft_pr") and pr:
        gh(["pr", "close", str(unit["draft_pr"]), "--comment", f"Superseded by {pr}: cplat dispatch shipped {unit['spec']} on {unit['branch']}."], cwd=repo)
    return [f"done {done['unit']}: {pr}"]


def _draft_ended(repo: Path, slug: str, unit: dict) -> None:
    """A draft unit ended (done or escalated): release the claim its spec run took on the retro issue and record the proposal as drafted
    (nothing is labelled, nothing merged)."""
    if unit.get("kind") != "draft":
        return
    if unit.get("retro_issue"):
        claim.release(repo, [int(unit["retro_issue"])], f"retro draft {unit['unit']} ended (cplat dispatch)")
    branch = git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=unit["worktree"], check=False)
    record = {"unit": unit["unit"], "branch": branch if branch.startswith("feature/") else None, "pr": unit.get("pr")}
    ds.update(slug, lambda st: st.setdefault("filler", {}).setdefault("drafted", {}).__setitem__(unit["key"], record))


def _note(unit: dict, reason: str) -> str:
    log = f"remote slot {unit['claim_id']}" if unit.get("claim_id") else _log_of(unit)
    return f"{ESCALATION_MARK}\n{reason}\nLog: {log}\nRemove the label {NEEDS_DECISION} to let cplat dispatch try again."


_ASKS_A_PERSON = re.compile(
    r"\b(?:the (?:coordinator|user|maintainer|owner|person) (?:must|needs? to|should|has to)"
    r"|(?:a person|someone|you) (?:must|needs? to|should)"
    r"|(?:please |must |needs? to |to be )(?:dismiss|approve|decide|renew|choose|confirm|answer)\w*"
    r"|needs? (?:a|your|the user's) decision)", re.I)


def _cause_for(reason: str, cause: str | None) -> str | None:
    """A stop whose reason asks a person to choose or act is a `decision`, whatever vague cause the session gave; a command
    the run's allowlist denied is `platform` first (#1209, #1316)."""
    import escalation_rules
    if (denied := escalation_rules.denial(cause or None, reason)) is not None:
        return denied.cause
    if cause in (None, "", "environment", "unknown") and _ASKS_A_PERSON.search(reason):
        return "decision"
    return cause


def escalate(repo: Path, slug: str, unit: dict, reason: str, cause: str | None, *, run: str | None = None, event: str = "escalated",
             pr: str | None = None, status: str = "escalated", stuck_reason: str | None = None) -> Step:
    """Release the claim, label the issue (a spec: each open tracked issue) `needs-decision` with the reason and the log path, finish the
    run record `escalated`, add the event and free the slot; the worktree stays. Without an open issue the item is held in the state."""
    repo = Path(repo)
    reason = reason.strip() or "the run escalated"
    if status != "stuck":
        cause = _cause_for(reason, cause)
    if stale := dispatch_platform.note(repo):
        reason = f"{reason}\n{stale}"
    open_issues = _open_issues(repo, _issues_of(unit))
    if open_issues:
        claim.release(repo, open_issues, f"escalated: {_one_line(reason, 200)} (cplat dispatch)")
        _ensure_label(repo, NEEDS_DECISION, "D93F0B", "a decision of the user holds this item (spec 167)")
        for n in open_issues:
            gh(["issue", "edit", str(n), "--add-label", NEEDS_DECISION], cwd=repo)
            gh(["issue", "comment", str(n), "--body", _note(unit, reason)], cwd=repo)
    if not open_issues or (status == "stuck" and unit["kind"] == "ship"):
        ds.hold(slug, unit["key"], "stuck" if status == "stuck" else "needs-decision", unit["unit"])
    ended = _end(repo, slug, unit, status, reason=reason, cause=cause, run=run, event=event, pr=pr)
    _draft_ended(repo, slug, ended)
    if status == "stuck":
        need = dispatch_notify.stuck_need(slug, ended, cause or "environment", reason=stuck_reason)
        dispatch_notify.write_needs(slug, [need])
        return Step([f"stuck {ended['unit']}: {_log_of(ended)}"], [need])
    return Step([f"escalated {ended['unit']}: {_one_line(reason)}"])


def make_stuck(repo: Path, slug: str, unit: dict) -> Step:
    """A unit that ended twice without finishing (cause `environment`): escalated and stuck, with a `stuck` need naming the log."""
    reason = f"unit {unit['unit']} ended twice without finishing (cause environment); log: {_log_of(unit)}"
    return escalate(repo, slug, unit, reason, "environment", status="stuck", event="stuck")


def restart(repo: Path, slug: str, unit: dict, policy, *, count: bool = True) -> list[str]:
    """Start the unit's process again in the same worktree with the same command; a fix worktree with uncommitted changes is stashed
    first. `count` False (a resumed pause) does not count as a restart."""
    wt = unit["worktree"]
    if unit["kind"] in ("fix", "draft") and git(["status", "--porcelain"], cwd=wt, check=False):
        git(["stash", "push", "-u", "-m", STASH_MESSAGE], cwd=wt, check=False)
    ds.clear_stop(wt)
    starts = int(unit.get("starts") or 1) + (1 if count else 0)
    synced = sync_branch(unit)
    try:
        pid = spawn(unit, policy)
    except OSError as e:
        return escalate(repo, slug, unit, f"the headless process could not be started: {e}", "environment").lines
    update_unit(wt, lambda u: u.update(pid=pid, starts=starts, status="running"))
    return [*([synced] if synced else []), f"restarted {unit['unit']} (start {starts})" if count else f"restarted {unit['unit']} (resumed)"]


# ---------------- pause ----------------

def pause_flags(units: list[dict]) -> list[str]:
    """Write the stop flag into every running unit (a landing unit is not interrupted); returns the units flagged."""
    flagged = []
    for u in units:
        if u.get("status") in ("starting", "running"):
            with contextlib.suppress(OSError, PlatformError):
                ds.set_stop(u["worktree"])
                flagged.append(u["unit"])
    return flagged


def clear_flags(units: list[dict]) -> None:
    for u in units:
        ds.clear_stop(u["worktree"])


def resume_paused(repo: Path, slug: str, unit: dict, policy) -> Step:
    """Resume a paused unit (claims kept, no restart counted): a unit whose pull request merged its head while it was paused is done
    (an earlier merged pull request of the branch, such as the spec's own, does not count), a fix
    whose session had ended with an open pull request lands, any other unit starts its process again."""
    repo = Path(repo)
    ds.clear_stop(unit["worktree"])
    pr = unit_pr(repo, unit["branch"]) if unit.get("branch") else None
    if pr and pr["state"] == "MERGED" and pr.get("headRefOid") == git(["rev-parse", "HEAD"], cwd=unit["worktree"], check=False):
        return Step(finish_done(repo, slug, unit, pr["url"]))
    if unit["kind"] == "fix":
        res = ds.read_result(unit["worktree"]) or {}
        if res.get("ended_at") and res.get("outcome") == "done" and pr and pr["state"] == "OPEN":
            return Step(_start_land(repo, unit, pr["url"]))
    return Step(restart(repo, slug, unit, policy, count=False))


# ---------------- adopt ----------------

def adopt(repo: Path, slug: str) -> list[dict]:
    """The units of the repo's dispatcher worktrees that are not ended, read from their unit files (nothing is kept in memory)."""
    return [u for u in ds.all_units(slug) if u.get("status") not in ENDED]


def adopted_lines(units: list[dict]) -> list[str]:
    """`adopted <unit> (pid N)` for each unit whose process still lives (a landing unit: its land process)."""
    out = []
    for u in units:
        pid = u.get("land_pid") if u.get("status") == "landing" else u.get("pid")
        if alive(pid):
            out.append(f"adopted {u['unit']} (pid {pid})")
    return out


# ---------------- stale close, cleanup ----------------

def close_stale(repo: Path, slug: str, number: int, evidence: str, why: str) -> list[str]:
    """The premise check found the issue resolved on `main`: comment, label `stale-premise` (made if missing), close; no unit."""
    repo = Path(repo)
    body = f"{STALE_MARK}\nResolved on main by {evidence}: {_one_line(why, 500)} (cplat dispatch premise check)."
    _ensure_label(repo, STALE_LABEL, "CFD3D7", "closed by the cplat dispatch premise check (spec 167)")
    gh(["issue", "edit", str(number), "--add-label", STALE_LABEL], cwd=repo)
    gh(["issue", "comment", str(number), "--body", body], cwd=repo)
    gh(["issue", "close", str(number)], cwd=repo)
    ds.events_add(slug, "stale", None, f"#{number}", evidence)
    ds.update(slug, lambda st: st.setdefault("stale_closed", []).append(number) if number not in st.get("stale_closed", []) else None)
    return [f"closed #{number} as stale: {evidence}"]


def cleanup(repo: Path, slug: str, read_at: str) -> list[str]:
    """Remove the worktree (and the local branch) of each ended unit whose work is on `main` (#1584): a done unit that ended before the
    snapshot read at `read_at` (from then on the snapshot shows the merge), and an escalated or stuck unit whose branch is merged. Its
    tokens are booked first. The worktree is removed without `--force`: one with uncommitted changes stays and is named in the report.
    A filler `task` keeps its worktree: its output files are its result."""
    repo = Path(repo)
    gone = []
    for u in ds.all_units(slug):
        if u.get("kind") == "task" or not u.get("worktree"):
            continue
        if u.get("status") == "done":
            if str(u.get("ended_at") or "9") <= read_at:
                gone.append(u)
        elif u.get("status") in ("escalated", "stuck") and u.get("branch") and not alive(u.get("pid")):
            pr = unit_pr(repo, u["branch"])
            ref = f"refs/heads/{u['branch']}"
            if pr and pr.get("state") == "MERGED" and _ref_exists(repo, ref) and git(["rev-parse", ref], cwd=repo, check=False) == pr.get("headRefOid"):
                gone.append(u)
    if not gone:
        return []
    _book(slug)
    out = []
    for u in gone:
        res = core.run(["git", "worktree", "remove", str(u["worktree"])], cwd=repo, check=False)
        if res.returncode != 0 and Path(u["worktree"]).exists():
            out.append(f"kept {u['unit']}: its worktree {u['worktree']} has uncommitted changes")
            continue
        dispatch_isolation.remove_tmp(u["worktree"])
        if u.get("branch"):
            git(["branch", "-D", u["branch"]], cwd=repo, check=False)
    return out
