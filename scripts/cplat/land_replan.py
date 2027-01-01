"""Spec 266: a PR that conflicts with main goes back to the build for a re-plan. A library for `cplat component build`
(buildcmd.py, `replan-land`, `replan-commit`, `replan-abort`) and for `cplat component ship land` (ship.py).

The land records a pending `land_replan` in the ship state (`back_to_build`). `start` turns it into the build's own re-plan
(spec 094, replan.py): the tasks that touch the conflicting paths lose `done` in the working tree's plan.md, one pending
conflict of kind `land` (partner `main`) per task. Only an accepted re-plan commits (`commit`): the plan and the spec status,
then the merge of `origin/main` with main's version of the recorded paths. Every failure leaves the branch as it was and
escalates `decision` (`abort`). No script resolves a conflict marker: the branch's change to those paths is dropped and the
reopened tasks build it again.
"""
from __future__ import annotations

import datetime as dt
import re
import tempfile
from pathlib import Path

import core
import gate_refresh
import gate_restamp
import land_merge
import land_specfiles
import replan
import runs
import ship
import spec as specmod
from core import PlatformError

KEY = "land_replan"
CHANGELOG = "back to building: re-plan after a land conflict (spec 266)"
MARKER = re.compile(r"^(?:<{7}|>{7}) ", re.M)
_TASK_ID = r"(?<![\w-]){}(?![\w-])"


class CannotStart(PlatformError):
    """Spec 295: a condition the land re-plan cannot start under; the message names it (`begin` stops once with it)."""


class LandStop(Exception):
    """The land stopped for a person (already escalated): one land re-plan was made in this run."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ---------------- ship state ----------------

def current(repo: Path) -> dict | None:
    """The ship state's `land_replan`, or None."""
    try:
        st = ship.load_state(repo)
    except PlatformError:  # not a git repository: no ship state
        return None
    lr = (st or {}).get(KEY)
    return lr if isinstance(lr, dict) and lr else None


def _paths_text(paths: list[str]) -> str:
    return ", ".join(paths)


def _question(pr: str) -> str:
    return f"Send {pr} back to the build for another land re-plan? (suggested: yes, answer to re-plan again)"


def back_to_build(repo: Path, st: dict, pr: str, paths: list[str]) -> str:
    """AC-266.1: record the land re-plan, phase `build`, and return the `back to build:` line. With a land re-plan made
    already (AC-266.5) it escalates `decision` and raises `LandStop`."""
    lr = st.get(KEY) or {}
    count = int(lr.get("count") or 0)
    if count >= 1:
        reason = (f"{pr} conflicts with main in {_paths_text(paths)} again; one land re-plan was already made: "
                  "rebase is a human decision")
        st[KEY] = {**lr, "state": "stopped", "pr": pr, "paths": list(paths), "reason": reason}
        ship.save_state(repo, st)
        ship.escalate(repo, reason, "decision", questions=[_question(pr)])
        raise LandStop(reason)
    st[KEY] = {"count": count, "state": "pending", "pr": pr, "paths": list(paths)}
    st["phase"] = "build"
    ship.save_state(repo, st)
    return f"back to build: {pr} conflicts with main in {_paths_text(paths)}; re-plan of the tasks that touch them"


def _stop(repo: Path, reason: str) -> str:
    """Phase `land`, the land re-plan `stopped`, escalate `decision`; returns the `STOPPED:` line."""
    st = ship.require_state(repo)
    lr = st.get(KEY) or {}
    st[KEY] = {**lr, "state": "stopped", "reason": reason}
    st["phase"] = "land"
    ship.save_state(repo, st)
    pr = lr.get("pr") or st.get("pr") or "the PR"
    ship.escalate(repo, reason, "decision", questions=[_question(pr)])
    return f"STOPPED: {reason}"


def abort(repo: Path, spec_ref: str, reason: str) -> str:
    """The land re-plan failed: the spec folder is restored by the caller (`replan.abort`). Escalates `decision`."""
    lr = current(repo) or {}
    pr = lr.get("pr") or "the PR"
    paths = _paths_text(lr.get("paths") or [])
    tasks = ", ".join(lr.get("tasks") or [])
    what = f"the land re-plan of {tasks} failed" if tasks else "the land re-plan failed"
    if lr.get("unassigned"):
        what += f" (no task lists {_paths_text(lr['unassigned'])})"
    return _stop(repo, f"{pr} conflicts with main in {paths}; {what}: {reason.strip().rstrip('.')}")


def is_land_stop(state: dict, mergeable: str | None) -> bool:
    """A stop is a land conflict from facts, not wording: phase `land` and a stopped land re-plan, a reason that says the PR
    conflicts with its base, or a PR GitHub reports as CONFLICTING."""
    if state.get("phase") != "land":
        return False
    if (state.get(KEY) or {}).get("state") == "stopped":
        return True
    if re.search(r"conflicts with", str(state.get("escalated") or "")):
        return True
    return (mergeable or "").upper() == "CONFLICTING"


def reopen_stop(state: dict) -> dict:
    """The stopped ship state, moved back to the build with a fresh land re-plan (AC-266.6: the count restarts at 0)."""
    lr = state.get(KEY) or {}
    return {**state, "phase": "build", KEY: {"count": 0, "state": "pending", "pr": state.get("pr"),
                                              "paths": list(lr.get("paths") or [])}}


# ---------------- git ----------------

def _git(repo: Path, *args: str, check: bool = True) -> str:
    proc = ship.run(["git", *args], cwd=repo, check=False)
    if check and proc.returncode != 0:
        last = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise PlatformError(f"git {args[0]} failed: {last[-1] if last else 'exit ' + str(proc.returncode)}")
    return proc.stdout.strip()


def _ok(repo: Path, *args: str) -> bool:
    return ship.run(["git", *args], cwd=repo, check=False).returncode == 0


# ---------------- the tasks of the paths (A9) ----------------

def _plan_tasks(sp: specmod.Spec) -> list[dict]:
    return [t for t in replan._tasks(sp) if not t.get("repo")]


def _lists(task: dict, path: str) -> bool:
    for f in task.get("files") or []:
        f = str(f)
        if path == f or (f.endswith("/") and path.startswith(f)):
            return True
    return False


def _owner_by_history(repo: Path, tasks: list[dict], path: str) -> str | None:
    """The newest first-parent commit of the branch that changed `path`: the task its `merge(<task>):` subject or its message
    (exactly one task id) names."""
    mb = _git(repo, "merge-base", "origin/main", "HEAD", check=False)
    if not mb:
        return None
    log = _git(repo, "log", "--first-parent", "-1", "--format=%s%x1f%B", f"{mb}..HEAD", "--", path, check=False)
    subject, _, message = log.partition("\x1f")
    ids = [str(t["id"]) for t in tasks]
    m = re.match(r"merge\((\S+?)\): ", subject)
    if m and m.group(1) in ids:
        return m.group(1)
    named = [i for i in ids if re.search(_TASK_ID.format(re.escape(i)), message)]
    return named[0] if len(named) == 1 else None


def _renamed_from(repo: Path, path: str, mb: str) -> str | None:
    """#1651: the name `path` had at the merge base when main renamed it (the file or its folder), else None."""
    if not mb:
        return None
    out = _git(repo, "diff", "-M", "--name-status", mb, "origin/main", check=False)
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0].startswith("R") and parts[2] == path:
            return parts[1]
    return None


def _clear_done_in_text(text: str, task_id: str) -> str | None:
    """Remove `done` from one task by editing only its line(s); None when the layout is not recognised."""
    m = re.match(r"---\n(.*?\n)---\n", text, flags=re.S)
    if not m:
        return None
    lines = m.group(1).splitlines(keepends=True)
    ident = rf"(?:id:\s*{re.escape(task_id)}\b|\{{[^\n]*?\bid:\s*{re.escape(task_id)}\b)"
    start = next((i for i, ln in enumerate(lines) if re.match(rf"\s*-\s+{ident}", ln)), None)
    if start is None:
        return None
    if re.match(r"\s*-\s+\{", lines[start]):
        ln = lines[start]
        new = re.sub(r",\s*done:\s*\w+", "", ln, count=1)
        if new == ln:
            new = re.sub(r"\bdone:\s*\w+\s*,\s*", "", ln, count=1)
        lines[start] = new
    else:
        indent = re.match(r"\s*", lines[start]).group(0)
        end = start + 1
        while end < len(lines) and re.match(rf"{indent}\s+\S", lines[end]) and not re.match(rf"{indent}-\s", lines[end]):
            end += 1
        for i in range(start + 1, end):
            if re.match(r"\s+done:\s*\S", lines[i]):
                del lines[i]
                break
    return text[:m.start(1)] + "".join(lines) + text[m.end(1):]


def _reopen(sp: specmod.Spec, tasks: list[str]) -> None:
    path = sp.dir / "plan.md"
    text = path.read_text()
    for t in tasks:
        edited = _clear_done_in_text(text, t)
        if edited is None:
            raise CannotStart(f"{sp.id}: the layout of plan.md is not one `replan-land` can edit (task {t})")
        text = edited
    path.write_text(text)


# ---------------- start ----------------

def _set_aside(repo: Path, sp: specmod.Spec) -> str:
    """AC-295.4: the uncommitted changes to tracked files as one commit on a local ref (plumbing, never `git stash`), then a
    clean tree. Returns the `SET ASIDE` line."""
    head = _git(repo, "rev-parse", "HEAD")
    index = _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "index")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_index = Path(tmp) / "index"
        if Path(index).is_file():
            tmp_index.write_bytes(Path(index).read_bytes())
        env = {"GIT_INDEX_FILE": str(tmp_index)}
        for args in (["add", "-u"], ["write-tree"]):
            got = ship.run(["git", *args], cwd=repo, check=False, env=env)
            if got.returncode != 0:
                raise CannotStart(f"the uncommitted changes could not be set aside: {(got.stderr or got.stdout).strip()}")
    tree = got.stdout.strip()
    msg = f"cplat: set aside before the land re-plan of {sp.id}"
    commit = _git(repo, *core.git_identity(repo), "commit-tree", tree, "-p", head, "-m", msg)
    ref = f"refs/cplat/set-aside/{sp.number}-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    _git(repo, "update-ref", ref, commit)
    count = len([ln for ln in _git(repo, "diff", "--name-only", head, commit).splitlines() if ln])
    _git(repo, "reset", "-q", "--hard", "HEAD")
    return f"SET ASIDE {count} changed files to {ref}"


def _join_diverged(repo: Path, branch: str) -> None:
    """AC-295.3: merge `origin/<branch>` into the local branch; no force, no rebase. A conflict aborts the merge and stops."""
    ident = core.git_identity(repo)
    got = ship.run(["git", *ident, "merge", "--no-ff", "--no-commit", f"origin/{branch}"], cwd=repo, check=False)
    if got.returncode == 0:
        _git(repo, *ident, "commit", "-q", "-s", "--no-edit")
        return
    conflicts = [ln for ln in _git(repo, "diff", "--name-only", "--diff-filter=U", check=False).splitlines() if ln]
    ship.run(["git", "merge", "--abort"], cwd=repo, check=False)
    where = f"; merging them conflicts in {_paths_text(conflicts)}" if conflicts else ""
    raise CannotStart(f"{branch} and origin/{branch} have diverged{where}")


def begin(repo: Path, spec_ref: str) -> tuple[int, list[str]]:
    """Spec 295: `start`, and every reason it cannot start stops once (`STOPPED: the land re-plan could not start: …`, exit 4)."""
    prefix = "the land re-plan could not start:"
    try:
        return start(repo, spec_ref)
    except PlatformError as e:
        reason = f"{prefix} {e}"
        try:
            has_state = ship.load_state(repo) is not None
        except PlatformError:
            has_state = False
        if not has_state:
            raise PlatformError(reason) from e
        return 4, [_stop(repo, reason)]

def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _restamp_reason(spec_id: str, since: str) -> str:
    return f"land re-plan of {spec_id}: main's samples, this branch's workflow change since {replan.short(since)}"


def _settle(repo: Path, st: dict, sp: specmod.Spec, *, pr: str, paths: list[str], theirs: list[str], pre: str, base: str,
            count: int, own: str, branch: str) -> tuple[int, list[str]]:
    """AC-298.9: only paths taken from main conflict, so no task is reopened: merge main, refresh the gate samples, back to
    `land`. Exit 3 of the refresh stops the run; exit 1 is a defect of the branch (the land re-plan stays pending)."""
    manifest = gate_restamp.MANIFEST in theirs
    note = ""
    try:
        land_merge.merge_base_into(repo, base, ship.run, label=branch, take_theirs=tuple(theirs), own_spec=own)
        if manifest:
            out = gate_refresh.refresh(repo, since=base, reason=_restamp_reason(sp.id, base))
            if out.code == 3:
                _git(repo, "reset", "-q", "--hard", pre)
                return 4, [_stop(repo, f"{pr} conflicts with main in {gate_restamp.MANIFEST}: cannot capture here: "
                                       f"{out.reason}")]
            if out.code != 0:
                _git(repo, "reset", "-q", "--hard", pre)
                return 1, [*out.lines, f"DEFECT: the gate samples could not be captured for {pr}; fix it, then run "
                                       f"cplat component build replan-land {sp.number} again"]
            note = f"; {out.lines[-1]}" if out.lines else ""
    except (land_merge.Unresolvable, PlatformError) as e:
        _git(repo, "reset", "-q", "--hard", pre, check=False)
        return 4, [_stop(repo, f"{pr} conflicts with main in {_paths_text(paths)}; merging main ({replan.short(base)}) "
                               f"failed: {e}")]
    st[KEY] = {"count": count}
    st["phase"] = "land"
    ship.save_state(repo, st)
    return 0, [f"SETTLED: merged main ({replan.short(base)}) into {branch}; took {_paths_text(theirs)} from main{note}; "
               "land again: cplat component ship land"]


def start(repo: Path, spec_ref: str) -> tuple[int, list[str]]:
    """`cplat component build replan-land`: exit code and lines."""
    sp = specmod.find(repo, spec_ref)
    if not sp.plan:
        raise CannotStart(f"{sp.id} has no plan.md", hint=f"run `/component:plan {sp.number}`")
    st = ship.load_state(repo)
    lr = (st or {}).get(KEY) or {}
    if not st or st.get("spec") != sp.id or lr.get("state") != "pending":
        raise CannotStart(f"{sp.id} has no pending land re-plan",
                          hint="`cplat component ship land` records one when the PR conflicts with main")
    if replan.pending(repo, sp.id):
        raise CannotStart("a re-plan is pending already", hint="finish it: `cplat component build replan-commit`")
    notes: list[str] = []
    if _git(repo, "status", "--porcelain", "--untracked-files=no"):
        notes.append(_set_aside(repo, sp))
    branch = _git(repo, "branch", "--show-current")
    if st.get("branch") and branch != st["branch"]:
        got = ship.run(["git", "checkout", "-q", st["branch"]], cwd=repo, check=False)
        if got.returncode != 0:
            last = (got.stderr or got.stdout or "").strip().splitlines()
            raise CannotStart(f"this checkout is on {branch or 'no branch'}, and {st['branch']} could not be checked out: "
                              f"{last[-1] if last else 'exit ' + str(got.returncode)}")
        branch = st["branch"]
    pr = lr.get("pr") or st.get("pr") or "the PR"
    _git(repo, "fetch", "-q", "origin", "main", branch)
    if _ok(repo, "rev-parse", "--verify", "-q", f"origin/{branch}"):
        ahead, behind = (_git(repo, "rev-list", "--left-right", "--count", f"HEAD...origin/{branch}").split() + ["0", "0"])[:2]
        if int(behind) and int(ahead):
            _join_diverged(repo, branch)
        elif int(behind):
            _git(repo, "merge", "-q", "--ff-only", f"origin/{branch}")
    base = _git(repo, "rev-parse", "origin/main")
    pre = _git(repo, "rev-parse", "HEAD")
    own = replan._rel_dir(repo, sp)
    try:
        paths = land_merge.unsettled_paths(repo, "origin/main", ship.run, own_spec=own)
    except land_merge.SpecDiffers as e:
        return 4, [_stop(repo, str(e))]
    mb = _git(repo, "merge-base", "HEAD", "origin/main", check=False)
    if mb:
        ours = set(_git(repo, "diff", "--name-only", mb, "HEAD").splitlines())
        theirs_changed = set(_git(repo, "diff", "--name-only", mb, "origin/main").splitlines())
        paths += [p for p in lr.get("paths") or []
                  if p not in paths and p in ours and p in theirs_changed and not land_specfiles.owns(own, p)]
    count = int(lr.get("count") or 0)
    if not paths:
        st[KEY] = {"count": count}
        st["phase"] = "land"
        ship.save_state(repo, st)
        return 0, [f"NOTHING TO RE-PLAN: {branch} merges main ({replan.short(base)}) without a conflict the land cannot settle; "
                   "land again: cplat component ship land"]
    tasks = _plan_tasks(sp)
    owned: dict[str, list[str]] = {}
    unassigned: list[str] = []
    theirs: list[str] = []
    for p in paths:
        if p == gate_restamp.MANIFEST and gate_restamp.applies(repo):
            theirs.append(p)
            continue
        owners = [str(t["id"]) for t in tasks if _lists(t, p)]
        old = None
        if not owners:
            old = _renamed_from(repo, p, mb)
            owners = [str(t["id"]) for t in tasks if old and _lists(t, old)]
        if not owners:
            owner = _owner_by_history(repo, tasks, p) or (_owner_by_history(repo, tasks, old) if old else None)
            if owner is None:
                unassigned.append(p)
                continue
            owners = [owner]
        for o in owners:
            owned.setdefault(o, []).append(p)
    if not owned and not unassigned:
        return _settle(repo, st, sp, pr=pr, paths=paths, theirs=theirs, pre=pre, base=base, count=count, own=own,
                       branch=branch)
    order = replan._plan_order(sp, list(owned))
    _reopen(sp, order)
    st[KEY] = {"count": count + 1, "state": "pending", "pr": pr, "paths": paths, "tasks": order,
               "unassigned": unassigned, "theirs": theirs, "pre": pre, "base": base}
    st["phase"] = "build"
    ship.save_state(repo, st)
    for t in order:
        replan.set_pending(repo, sp.id, t, {"kind": "land", "with": "main", "paths": owned[t], "branch": pre,
                                            "base": base, "at": pre})
    if order:
        runs.add_to(st.get("run_id"), "land_replans", {"pr": pr, "paths": paths, "tasks": order, "at": _now()})
    lines = notes + [f"LAND RE-PLAN {sp.id}: {pr} conflicts with main ({replan.short(base)}) in {_paths_text(paths)}"]
    lines += [f"REOPENED {t}: {_paths_text(owned[t])}" for t in order]
    lines += [f"UNASSIGNED {p}: no task lists it; the architect adds it to the files of exactly one task" for p in unassigned]
    lines += [f"TAKEN FROM MAIN {p}: the gate samples are refreshed after the reopened tasks" for p in theirs]
    lines.append(f"NEXT: the architect in re-plan mode with `cplat component build state {sp.number}`, "
                 f"then `cplat component build replan-commit {sp.number}`")
    return 0, lines


# ---------------- commit ----------------

def _set_building(sp: specmod.Spec) -> None:
    path = sp.dir / "spec.md"
    meta, body = specmod.load(path)
    meta["status"] = "building"
    specmod.save(path, meta, specmod.add_changelog(body, CHANGELOG))


def _markers(repo: Path, pre: str) -> list[str]:
    found = []
    for name in _git(repo, "diff", "--name-only", "--diff-filter=d", f"{pre}..HEAD").splitlines():
        try:
            data = (repo / name).read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        if MARKER.search(data.decode("utf-8", "replace")):
            found.append(name)
    return found


def _fail(repo: Path, sp: specmod.Spec, pre: str, reason: str) -> tuple[int, list[str]]:
    _git(repo, "reset", "-q", "--hard", pre)
    replan.clear_pending(repo, sp.id)
    return 4, [abort(repo, sp.id, reason)]


def commit_land(repo: Path, sp: specmod.Spec, pend: dict[str, dict]) -> tuple[int, list[str]]:
    """Steps 1-5 of `replan-commit` for a land re-plan: the plan and the spec status are committed, then `origin/main` is
    merged with main's version of the recorded paths. Any failure resets the branch to its head before the re-plan.
    `pend` may be empty: the architect then only assigned unassigned paths, and the tasks that gained them are reopened here."""
    lr = current(repo) or {}
    pre, base = str(lr.get("pre") or ""), str(lr.get("base") or "")
    if not pre or not base:
        raise PlatformError("the land re-plan has no recorded head: run `cplat component build replan-land` first")
    own = replan._rel_dir(repo, sp)
    paths = [p for p in lr.get("paths") or [] if not land_specfiles.owns(own, p)]
    unassigned = [str(p) for p in lr.get("unassigned") or []]
    theirs = [str(p) for p in lr.get("theirs") or []]
    assigned: dict[str, list[str]] = {}
    joined: dict[str, str] = {}
    for p in unassigned:
        for t in _plan_tasks(sp):
            if _lists(t, p):
                assigned.setdefault(str(t["id"]), []).append(p)
                joined.setdefault(p, str(t["id"]))
    pend = dict(pend)
    if assigned:
        _reopen(sp, list(assigned))
    for t in assigned:
        if t not in pend:
            pend[t] = {"kind": "land", "with": "main", "paths": assigned[t], "branch": pre, "base": base, "at": pre}
            replan.set_pending(repo, sp.id, t, pend[t])
    order = replan._plan_order(sp, list(pend))
    _set_building(sp)
    index = specmod.write_index(repo)
    rel = [f"{replan._rel_dir(repo, sp)}/plan.md", f"{replan._rel_dir(repo, sp)}/spec.md", str(index.relative_to(repo))]
    subject = f"chore(plan): {sp.id} re-plan {', '.join(order) or 'no task'} after a land conflict"
    body = (f"Conflicting files: {_paths_text(paths)}\nRe-planned: "
            + (", ".join(f"{t} (conflicts with main)" for t in order) or "no task"))
    trailers = [f"Replan-Spec: {sp.id}", "Replan-Kind: land"]
    for t in order:
        e = pend[t]
        trailers.append(f"Replan-Task: {t} with=main branch={e.get('branch')} base={e.get('base') or base} "
                        f"paths={','.join(e.get('paths') or [])}")
    replan._git(repo, "add", "--", *rel)
    replan._git(repo, *core.git_identity(repo), "commit", "-q", "-s", "-m", subject, "-m", body, "-m",
                "\n".join(trailers), "--", *rel)
    sha = replan._git(repo, "rev-parse", "HEAD")
    branch = _git(repo, "branch", "--show-current") or "the branch"
    try:
        land_merge.merge_base_into(repo, base, ship.run, label=branch, take_theirs=tuple(paths), own_spec=own)
    except (land_merge.Unresolvable, PlatformError) as e:      # SpecDiffers is an Unresolvable
        return _fail(repo, sp, pre, f"merging main ({replan.short(base)}) failed: {e}")
    if bad := _markers(repo, pre):
        return _fail(repo, sp, pre, f"conflict markers are left in {_paths_text(bad)} after merging main")
    replan.clear_pending(repo, sp.id)
    st = ship.require_state(repo)
    done = {**(st.get(KEY) or {}), "state": "planned", "commit": sha,
            "tasks": replan._plan_order(sp, list({*(lr.get("tasks") or []), *assigned}))}
    if gate_restamp.MANIFEST in theirs:
        done["restamp"] = base
    st[KEY] = done
    ship.save_state(repo, st)
    if assigned:
        runs.add_to(st.get("run_id"), "land_replans", {"pr": lr.get("pr"), "paths": unassigned, "tasks": list(assigned),
                                                       "assigned": joined,
                                                       "at": _now()})
    try:
        import units
        data = units._read(repo)
        if data and data.get("spec") == sp.id:
            units.prepare(repo, data.get("command", "ship"), sp.id)
    except Exception:  # noqa: BLE001  (the units follow the plan on their next detection)
        pass
    return 0, [f"RE-PLANNED {', '.join(order)} after a land conflict in {replan.short(sha)}; merged main "
               f"({replan.short(base)}) into {branch}, taken from main: {_paths_text(paths)}"]


def after_task(repo: Path, sp: specmod.Spec) -> tuple[int, list[str]]:
    """`cplat component build resolved`: once every task of a planned land re-plan is done, refresh the gate samples
    (AC-298.9). Exit 4 and a `STOPPED:` line when the refresh exits 3, exit 1 and `DEFECT:` when it exits 1."""
    lr = current(repo) or {}
    base = str(lr.get("restamp") or "")
    if lr.get("state") != "planned" or not base:
        return 0, []
    fresh = specmod.find(repo, sp.id)
    ids = set(lr.get("tasks") or [])
    if any(not t.get("done") for t in replan._tasks(fresh) if t.get("id") in ids):
        return 0, []
    out = gate_refresh.refresh(repo, since=base, reason=_restamp_reason(sp.id, base))
    pr = lr.get("pr") or "the PR"
    if out.code == 3:
        return 4, [_stop(repo, f"{pr} conflicts with main in {gate_restamp.MANIFEST}: cannot capture here: {out.reason}")]
    if out.code != 0:
        task = sorted(ids)[-1] if ids else "<task>"
        return 1, [*out.lines, f"DEFECT: the gate samples could not be captured for {pr}; fix it, then run "
                               f"cplat component build resolved {sp.number} {task} again"]
    st = ship.require_state(repo)
    st[KEY] = {k: v for k, v in (st.get(KEY) or {}).items() if k != "restamp"}
    ship.save_state(repo, st)
    return 0, out.lines
