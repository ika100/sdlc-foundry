"""The shared landing of a pull request (spec 171): `ship land` and `pr wait --merge` settle through here.

  land_merge.wait_green(...)    ship.wait_checks, again while a push moved the head, a conflict regenerated
  land_merge.settle(...)        inside the merge lock: catch up, merge on the head the checks were judged on
  land_merge.merge(...)         `gh pr merge --squash --match-head-commit`, never `--delete-branch`
  land_merge.cleanup(...)       the steps after a merge GitHub accepted; a failure is a WARNING line, never a failed land
  land_merge.regenerate(...)    a conflict in a generated file (docs/backlog.md) is merged, regenerated, committed, pushed
  land_merge.merge_base_into()  the merge part of that, reusable: the base merged into the checked-out branch, nothing pushed
                                (`take_theirs=` paths take the base's version first, spec 266)
  land_merge.unsettled_paths()  the paths a trial merge of the base leaves that no resolution settles (always aborted)
  land_merge.for_spec()         the land's mode for one spec: `Mode.own_spec` names the folder whose spec.md and plan.md the
                                merge settles through `land_specfiles` (spec 266, AC-266.8); `SpecDiffers` is the stop of a
                                spec.md or plan.md that both sides changed (a person's decision, never a re-plan)

Three modes (`Mode`): CATCH_UP follows the base, RELEASE never touches the branch, REMOTE (spec 254) follows the base on
GitHub only and never touches the checkout: no regeneration, no local cleanup (a conflict stops it as `Unresolvable`).

A merge GitHub accepted is a merge (AC-171.3); a head that was pushed after its checks is waited for (AC-171.4); a conflict
that only touches a generated block has one right answer (AC-171.6). Everything else about a conflict stays a person's
decision (`Unresolvable`, which names the paths no resolution settles in `paths`). What such a conflict means is the re-plan's
decision (spec 266), not this module's. `run` is the caller's `run` (`ship.run` / `pr.run`), `gh` goes through `ship.gh`.
"""
from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import adr
import core
import dispatch_state
import e2e_gate
import events
import land_resolve
import land_specfiles
import merge_lock
import rulescheck
import runs
import ship
import spec
from core import PlatformError


@dataclass(frozen=True)
class Generated:
    """A file with a generated block: the markers around it and the generator that rewrites it."""
    start: str
    end: str
    write: Callable[[Path], object]


GENERATED: dict[str, Generated] = {spec.BACKLOG.as_posix(): Generated(start=spec.START, end=spec.END, write=spec.write_index)}
MAX_REGEN_ROUNDS = 3
PLACEHOLDER = "<!-- cplat: generated block (spec 171) -->"


class Unresolvable(merge_lock.Conflict):
    """A conflict with the base that stays a person's decision. `paths`: the paths no resolution settles, () for a stop
    that is not a path conflict."""

    def __init__(self, message: str, hint: str | None = None, paths: tuple[str, ...] | list[str] = ()):
        super().__init__(message, hint)
        self.paths = tuple(paths)


class SpecDiffers(Unresolvable):
    """AC-266.8: the spec's own spec.md or plan.md differs on both sides where only a person can say which text holds. It names
    no path (`paths == ()`): the land stops for a decision and never goes back to the build."""

    def __init__(self, spec_id: str, differs: land_specfiles.Differs):
        self.spec, self.criteria, self.what = spec_id, tuple(differs.criteria), tuple(differs.what)
        ids = ", ".join(self.criteria)
        if "acceptance criteria hash" in self.what:
            msg = (f"{spec_id}: main changed the acceptance criteria ({ids or 'see spec.md'}) after this branch's plan was written; "
                   "which criteria hold is a person's decision")
        elif self.what and self.what[0] == "plan.md":
            msg = (f"{spec_id}: main and this branch both changed plan.md beyond its done marks; "
                   "which plan holds is a person's decision")
        else:
            msg = (f"{spec_id}: main and this branch both changed the approved text of spec.md ({ids or ', '.join(self.what)}); "
                   "which text holds is a person's decision")
        super().__init__(msg, hint="correct the spec on the branch or on main, then run the land again")


class MergeFailed(PlatformError):
    """GitHub refused the merge for a reason that is neither a conflict nor a moved head."""


@dataclass(frozen=True)
class Mode:
    """What a land may do to the pull request's branch: follow its base (catch-up), or never touch it (release)."""
    name: str
    catch_up: bool
    local: bool = True          # False: never touches the checkout (no regeneration, no local cleanup)
    own_spec: str = ""          # spec 266: the repo-relative spec folder whose spec.md/plan.md the land settles; "" = none
    ship: bool = False          # spec 295: a ship's land: a refused catch-up is judged by the trial merge, never "a human decision"


CATCH_UP = Mode("catch-up", True)
RELEASE = Mode("release", False)
REMOTE = Mode("remote", True, False)


def for_spec(repo: Path, spec_ref: str | None) -> Mode:
    """CATCH_UP of a ship's land (`ship=True`) that settles the own spec.md/plan.md of `spec_ref`; without such a spec only
    `ship=True`."""
    ship_mode = replace(CATCH_UP, ship=True)
    if not spec_ref:
        return ship_mode
    try:
        rel = spec.find(repo, str(spec_ref)).dir
        rel = rel.relative_to(repo) if rel.is_absolute() else rel
    except (PlatformError, ValueError):
        return ship_mode
    return replace(ship_mode, own_spec=rel.as_posix())


MAX_REFUSALS = 3
REFUSED = re.compile(r"required status check|is expected|head branch was modified|base branch was modified|match-head-commit", re.I)


class BaseMoved(PlatformError):
    """RELEASE only: the branch is behind its base or conflicts with it, and the land does not change the branch."""

    def __init__(self, url: str, base: str):
        super().__init__(f"{url} is behind {base}: {base} moved",
                         hint=f"update the branch of the pull request to {base} (and let its checks run), then run the land again")
        self.base, self.url = base, url


class AlreadyMerged(Exception):
    """#1488: GitHub merged the pull request during the land (auto-merge, a person): nothing is pushed to its branch."""

    def __init__(self, url: str, sha: str):
        super().__init__(f"{url} is already merged")
        self.url, self.sha = url, sha


def ensure_open(repo: Path, url: str) -> None:
    """#1488: `AlreadyMerged` when GitHub shows the pull request merged; read before the land updates or merges its branch."""
    view = _view(repo, url, "state,mergeCommit")
    if view.get("state") == "MERGED":
        raise AlreadyMerged(url, (view.get("mergeCommit") or {}).get("oid") or "")


class MergeRefused(MergeFailed):
    """GitHub refused the merge `MAX_REFUSALS` times in one land (a pending required check or a moved head)."""

    def __init__(self, reason: str):
        super().__init__(f"merge refused {MAX_REFUSALS} times: {reason}",
                         hint="wait for the checks of the pull request, then run the land again")
        self.reason = reason


@dataclass
class Rounds:
    """Regeneration rounds (AC-171.6) and refused merges (AC-178.3) used by one land invocation."""
    used: int = 0
    refused: int = 0
    reason: str = ""


@dataclass
class Settled:
    status: str                                  # "merged" | "red"
    lines: list[str] = field(default_factory=list)
    cs: list[dict] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    sha: str = ""                                # the merge commit
    updated: bool = False                        # the branch head changed on GitHub (catch-up or regeneration)
    kept: bool = False                           # the merged head kept an e2e (spec 220)


def _last_line(res) -> str:
    """The last non-empty line of a command's error output (else its output), else `exit <code>`."""
    for text in (res.stderr, res.stdout):
        lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
        if lines:
            return lines[-1]
    return f"exit {res.returncode}"


def _view(repo: Path, url: str, fields: str) -> dict:
    try:
        data = json.loads(ship.gh(["pr", "view", url, "--json", fields], cwd=repo, check=False) or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _reset_watch(watch: ship.CheckWatch) -> None:
    """A new head starts the watch over, as `CheckWatch._current` does."""
    watch.reported.clear()
    watch.queued_since.clear()
    watch.stale_seen.clear()
    watch.healed.clear()
    watch.cancel_seen.clear()


def await_head(watch: ship.CheckWatch, sha: str, polls: int = merge_lock.HEAD_POLLS) -> bool:
    """Wait until GitHub shows `sha` as the head of the pull request; then the watch carries it."""
    for attempt in range(polls):
        if watch.head_sha() == sha:
            if watch.head not in (None, sha):
                _reset_watch(watch)
            watch.head = sha
            return True
        if attempt < polls - 1:
            ship.sleep(2)
    return False


def _not_local(repo: Path, url: str) -> Unresolvable:
    return Unresolvable(f"{url} conflicts with {_view(repo, url, 'baseRefName').get('baseRefName') or 'main'}: "
                        "a background land does not touch the checkout")


def _base_moved(repo: Path, url: str) -> BaseMoved:
    return BaseMoved(url, _view(repo, url, "baseRefName").get("baseRefName") or "main")


def ensure_current(repo: Path, url: str) -> None:
    """`BaseMoved` when the branch is behind its base or conflicts with it; `merge_lock.Unknown` when that is unreadable."""
    base = _view(repo, url, "baseRefName").get("baseRefName") or "main"
    if _view(repo, url, "mergeable").get("mergeable") == "CONFLICTING":
        raise BaseMoved(url, base)
    head = _view(repo, url, "headRefOid").get("headRefOid")
    behind = merge_lock._behind(repo, merge_lock.slug_of(repo, url), url, head)[0] if head else None
    if behind is None:
        raise merge_lock.Unknown(f"could not tell whether {url} is behind its base, so it is not merged",
                                 hint="run the land again; no pull request merges on a guess")
    if behind > 0:
        raise BaseMoved(url, base)


def _conflicts_locally(repo: Path, url: str, run) -> bool:
    """#1648: no check was reported, and GitHub's `mergeable` may still read UNKNOWN (a conflicting PR gets no pull_request
    run): true when it says CONFLICTING, or when merging the base into the PR head conflicts here."""
    view = _view(repo, url, "mergeable,baseRefName,headRefOid")
    if view.get("mergeable") == "CONFLICTING":
        return True
    if view.get("mergeable") == "MERGEABLE":
        return False
    base, head = view.get("baseRefName") or "main", view.get("headRefOid") or ""
    if not head or _git(repo, run, "fetch", "-q", "origin", base).returncode != 0:
        return False
    return _git(repo, run, "merge-tree", "--write-tree", f"origin/{base}", head).returncode == 1


def wait_green(repo: Path, url: str, watch: ship.CheckWatch, timeout: float, interval: float, rounds: Rounds,
               run, mode: Mode = CATCH_UP) -> tuple[str, list[dict], list[dict], list[str]]:
    """The checks of the head: again while a push moved the head during the last poll, and a conflict with the base
    is regenerated (or stops as `Unresolvable`) before they are waited for again; a RELEASE land stops as `BaseMoved`."""
    lines: list[str] = []
    while True:
        try:
            status, cs, failed = ship.wait_checks(watch, timeout, interval)
        except (ship.Conflicting, ship.NoChecks) as e:
            if not isinstance(e, ship.Conflicting) and (isinstance(e, ship.AwaitingApproval) or not (mode.catch_up and mode.local)
                                                        or not _conflicts_locally(repo, url, run)):
                raise      # outside a ship land, pr wait keeps its message
            if not mode.catch_up:
                raise _base_moved(repo, url) from e
            if not mode.local:
                raise _not_local(repo, url) from e
            lines += regenerate(repo, url, watch, rounds, run, mode)
            continue
        if status == "red" or not watch.head or watch.head_sha() in (None, watch.head):
            return status, cs, failed, lines


LANDED_POLLS = 6      # #1184: re-reads after a failed `gh pr merge` ...
LANDED_PAUSE = 5.0    # ... over about 30 s, since GitHub's API lags its base branch after a merge
LANDED_PAGE = 50


def _number(url: str, view: dict) -> str:
    n = view.get("number")
    if n:
        return str(n)
    m = re.search(r"/pull/(\d+)", url or "")
    return m.group(1) if m else ""


def landed(repo: Path, url: str, view: dict) -> str | None:
    """#1184: the sha of a commit on the base whose subject ends with `(#N)` (the squash of this pull request), "" when
    there is none, None when the base is unreadable. One API call; `view` carries number, baseRefName, createdAt."""
    number = _number(url, view)
    if not number:
        return None
    base = view.get("baseRefName") or "main"
    query = f"sha={base}&per_page={LANDED_PAGE}" + (f"&since={view['createdAt']}" if view.get("createdAt") else "")
    try:
        commits = json.loads(ship.gh(["api", f"repos/{merge_lock.slug_of(repo, url)}/commits?{query}"], cwd=repo, check=False) or "null")
    except ValueError:
        return None
    if not isinstance(commits, list):
        return None
    mark = re.compile(rf"\(#{number}\)\s*$")
    for c in commits:
        subject = (((c or {}).get("commit") or {}).get("message") or "").splitlines()[:1]
        if subject and mark.search(subject[0]):
            return c.get("sha") or ""
    return ""


def merge(repo: Path, url: str, head: str | None, run, polls: int = LANDED_POLLS, pause: float = LANDED_PAUSE) -> tuple[str, str]:
    """("merged", merge commit) | ("head-moved", new head) | ("refused", reason) | ("conflicting", ""); `MergeFailed` otherwise.
    After a failed `gh pr merge` the pull request and its base are read again `polls` times, `pause` s apart (#1184): a
    merge GitHub reported as failed may have landed, and its squash commit on the base is a merge."""
    cmd = ["gh", "pr", "merge", url, "--squash"] + (["--match-head-commit", head] if head else [])
    res = run(cmd, cwd=repo, check=False)
    if res.returncode == 0:
        events.merged(repo, url)
        return "merged", (_view(repo, url, "mergeCommit").get("mergeCommit") or {}).get("oid") or ""
    detail = _last_line(res)
    unknown = False
    for attempt in range(max(polls, 1)):
        view = _view(repo, url, "state,mergeable,headRefOid,mergeCommit,number,baseRefName,createdAt")
        if view.get("state") == "MERGED":
            events.merged(repo, url)
            return "merged", (view.get("mergeCommit") or {}).get("oid") or ""
        sha = landed(repo, url, view)
        if sha:
            events.merged(repo, url)
            return "merged", sha
        unknown = sha is None or not view
        new = view.get("headRefOid")
        if head and new and new != head:
            return "head-moved", new
        if view.get("mergeable") == "CONFLICTING":
            return "conflicting", ""
        if REFUSED.search(detail):
            return "refused", detail
        if attempt < polls - 1:
            ship.sleep(pause)
    base = (view.get("baseRefName") if view else None) or "main"
    if unknown:
        hint = (f"whether it landed is unknown: check the pull request and the history of {base} for a commit ending in "
                f"(#{_number(url, view)}) before you merge again")
    else:
        hint = (f"read the error; the pull request is open and {base} has no commit of it, so check both once more, "
                "then merge again")
    raise MergeFailed(f"merging {url} failed: {detail}", hint=hint)


def _worktrees(repo: Path, run) -> list[tuple[Path, str]]:
    """(path, branch) of every worktree of the repository; the branch is "" for a detached one."""
    res = run(["git", "worktree", "list", "--porcelain"], cwd=repo, check=False)
    out: list[tuple[Path, str]] = []
    path, branch = None, ""
    for ln in (res.stdout or "").splitlines() + [""]:
        if ln.startswith("worktree "):
            path, branch = Path(ln[len("worktree "):]), ""
        elif ln.startswith("branch refs/heads/"):
            branch = ln[len("branch refs/heads/"):]
        elif not ln and path is not None:
            out.append((path, branch))
            path = None
    return out


def _step(name: str, warnings: list[str], fn: Callable[[], object]) -> bool:
    """Run one cleanup step; a failure (a non-zero git exit or an exception) is one WARNING line."""
    try:
        res = fn()
    except Exception as e:  # noqa: BLE001
        text = [ln.strip() for ln in str(e).splitlines() if ln.strip()]
        warnings.append(f"WARNING: {name} failed: {text[-1] if text else type(e).__name__}")
        return False
    if getattr(res, "returncode", 0) != 0:
        warnings.append(f"WARNING: {name} failed: {_last_line(res)}")
        return False
    return True


def cleanup(repo: Path, url: str, run, local: bool = True) -> list[str]:
    """After a merge GitHub accepted: the remote branch, then the local steps (not with `local=False`). WARNING lines and the
    line naming the updated local base, never an exception."""
    warnings: list[str] = []
    try:
        view = _view(repo, url, "headRefName,baseRefName,isCrossRepository")
        head, base = view.get("headRefName") or "", view.get("baseRefName") or "main"
        slug = merge_lock.slug_of(repo, url)
        if head and not view.get("isCrossRepository"):
            def delete_remote():
                res = run(["gh", "api", "-X", "DELETE", f"repos/{slug}/git/refs/heads/{head}"], cwd=repo, check=False)
                if res.returncode != 0 and "does not exist" in f"{res.stderr}\n{res.stdout}".lower():
                    return None            # GitHub deleted it already
                return res
            _step(f"deleting the remote branch {head}", warnings, delete_remote)
        if not local or not head or dispatch_state.slug_of(repo) != slug:
            return warnings
        _local(repo, head, base, run, warnings)
    except Exception as e:  # noqa: BLE001
        warnings.append(f"WARNING: cleanup failed: {str(e).strip() or type(e).__name__}")
    return warnings


def _local(repo: Path, head: str, base: str, run, warnings: list[str]) -> None:
    top = run(["git", "rev-parse", "--show-toplevel"], cwd=repo, check=False).stdout.strip()
    here = Path(top).resolve() if top else repo.resolve()
    trees = [(p.resolve() if p.exists() else p, b) for p, b in _worktrees(repo, run)]
    elsewhere = any(b == base and p != here for p, b in trees)
    exists = run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{head}"], cwd=repo, check=False).returncode == 0
    if elsewhere:      # the base is checked out in another worktree: no switch, no pull (A3)
        if exists and not any(b == head for _, b in trees):
            _step(f"deleting the local branch {head}", warnings, lambda: run(["git", "branch", "-D", "-q", head], cwd=repo, check=False))
        return
    if trees and trees[0][0] != here:   # a linked worktree does not take the base branch from the main checkout (#789)
        _step(f"updating origin/{base}", warnings, lambda: run(["git", "fetch", "-q", "origin", base], cwd=repo, check=False))
        if _step(f"detaching at origin/{base}", warnings,
                 lambda: run(["git", "switch", "-q", "--detach", f"origin/{base}"], cwd=repo, check=False)) and exists:
            _step(f"deleting the local branch {head}", warnings, lambda: run(["git", "branch", "-D", "-q", head], cwd=repo, check=False))
        return
    current = run(["git", "branch", "--show-current"], cwd=repo, check=False).stdout.strip()
    if current != base and not _step(f"switching to {base}", warnings, lambda: run(["git", "switch", "-q", base], cwd=repo, check=False)):
        return
    if _step(f"updating {base}", warnings, lambda: run(["git", "pull", "-q", "--ff-only"], cwd=repo, check=False)):
        sha = run(["git", "rev-parse", "--short", "HEAD"], cwd=repo, check=False).stdout.strip()
        warnings.append(f"local {base}: up to date at {sha}, no git pull needed")    # journey 35: said, so nobody pulls again
    if exists:
        _step(f"deleting the local branch {head}", warnings, lambda: run(["git", "branch", "-D", "-q", head], cwd=repo, check=False))


# ---------------- regeneration of a conflict in a generated file ----------------

def _human(url: str, base: str, why: str, ship_mode: bool = False) -> Unresolvable:
    if ship_mode:      # spec 295: a ship's land never calls a refused catch-up "a human decision"
        return Unresolvable(f"{url} could not be brought up to {base}: {why}", hint="fix that, then run the land again")
    return Unresolvable(f"{url} conflicts with {base}: rebase is a human decision ({why})",
                        hint="resolve the conflict on the branch, then run the land again")


def _git(repo: Path, run, *args: str, check: bool = False):
    return run(["git", *args], cwd=repo, check=check)


def _abort(repo: Path, run) -> None:
    _git(repo, run, "merge", "--abort")


def _mask(text: str, g: Generated) -> str | None:
    """`text` with the generated block replaced by one placeholder line; None when the markers are not there."""
    s = text.find(g.start)
    e = text.find(g.end, s + len(g.start)) if s >= 0 else -1
    if s < 0 or e < 0:
        return None
    return text[:s] + PLACEHOLDER + text[e + len(g.end):]


def _regenerate_file(repo: Path, url: str, path: str, g: Generated, run) -> str | None:
    """Merge the hand-written part of `path` as text and regenerate its block; the reason it cannot be, else None."""
    stages = []
    for n in (1, 2, 3):
        res = _git(repo, run, "show", f":{n}:{path}")
        masked = _mask(res.stdout, g) if res.returncode == 0 else None
        if masked is None:
            return f"{path} outside its generated block: stage {n} has no generated block"
        stages.append(masked)
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for name, text in zip(("base", "ours", "theirs"), (stages[0], stages[1], stages[2])):
            f = Path(tmp) / name
            f.write_text(text)
            files.append(str(f))
        res = _git(repo, run, "merge-file", "-p", files[1], files[0], files[2])
    if res.returncode != 0:
        return f"{path} outside its generated block"
    if res.stdout.count(PLACEHOLDER) != 1:
        return f"{path} outside its generated block: the block was changed"
    (repo / path).write_text(res.stdout.replace(PLACEHOLDER, f"{g.start}\n{g.end}", 1))
    g.write(repo)
    _git(repo, run, "add", path, check=True)
    return None


def _contains(repo: Path, run, ref: str) -> bool:
    return _git(repo, run, "merge-base", "--is-ancestor", ref, "HEAD").returncode == 0


def merge_base_into(repo: Path, base_ref: str, run, *, label: str, keep_ours: tuple[str, ...] = (),
                    take_theirs: tuple[str, ...] = (), own_spec: str = "") -> list[str]:
    """Merge `base_ref` into the checked-out branch (`--no-ff`, signed-off commit): generated files are regenerated, the files
    `land_resolve` handles are resolved, every path under a `keep_ours` prefix keeps the branch's side, every `take_theirs`
    path takes `base_ref`'s version (or is removed when `base_ref` has none), the spec.md and plan.md of `own_spec` are
    settled by `land_specfiles` (`SpecDiffers` when only a person can). Any other conflict
    aborts the merge as `Unresolvable`; a `base_ref` the branch already contains is no merge. Returns the lines saying what
    was done."""
    if _contains(repo, run, base_ref):
        return [f"{label} already contains {base_ref}"]
    return _merge_base(repo, base_ref, run, label=label, into=label, keep_ours=keep_ours, take_theirs=take_theirs,
                       own_spec=own_spec)


def _unmerged(repo: Path, run) -> list[str]:
    return [p for p in _git(repo, run, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() if p]


def _show(repo: Path, run, ref: str) -> str:
    res = _git(repo, run, "show", ref)
    return res.stdout if res.returncode == 0 else ""


def _settle_own(repo: Path, run, own_spec: str, unmerged: list[str]) -> list[str]:
    """AC-266.8: settle the unmerged spec.md and plan.md of `own_spec` from the three stages (`land_specfiles`), stage the
    result and check the plan's hash against the settled criteria. The paths settled; `SpecDiffers` when only a person can."""
    owned = [p for p in unmerged if land_specfiles.owns(own_spec, p)]
    if not owned:
        return []
    try:
        for p in owned:
            stages = [_show(repo, run, f":{n}:{p}") for n in (1, 2, 3)]
            merge = land_specfiles.merge_spec if p.endswith("/spec.md") else land_specfiles.merge_plan
            (repo / p).write_text(merge(*stages))
            _git(repo, run, "add", "--", p, check=True)
        land_specfiles.check_hash(_show(repo, run, f"HEAD:{own_spec}/spec.md"),
                                  (repo / own_spec / "spec.md").read_text(), (repo / own_spec / "plan.md").read_text())
    except land_specfiles.Differs as e:
        raise SpecDiffers(Path(own_spec).name, e) from e
    return owned


def unsettled_paths(repo: Path, base_ref: str, run, own_spec: str = "") -> list[str]:
    """The paths a trial merge of `base_ref` leaves unmerged that are not generated and that `land_resolve` does not handle;
    the spec.md and plan.md of `own_spec` are settled (a `SpecDiffers` raised) and left out.
    The merge is always aborted: HEAD, the index and the tree are as before. [] when the branch contains `base_ref` or the
    merge is clean."""
    if _git(repo, run, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise PlatformError("this checkout has uncommitted changes to tracked files",
                            hint="commit or discard them, then run it again")
    if _contains(repo, run, base_ref):
        return []
    try:
        _git(repo, run, "merge", "--no-ff", "--no-commit", base_ref)
        owned = _settle_own(repo, run, own_spec, _unmerged(repo, run))
        return [p for p in _unmerged(repo, run) if p not in GENERATED and not land_resolve.handles(p) and p not in owned]
    finally:
        _git(repo, run, "merge", "--abort")


def _merge_base(repo: Path, base_ref: str, run, *, label: str, into: str, keep_ours: tuple[str, ...],
                take_theirs: tuple[str, ...] = (), own_spec: str = "", ship_mode: bool = False) -> list[str]:
    """The merge of `merge_base_into` (`label` names the branch in a stop, `into` in the first line); `regenerate` calls it
    with the pull request's URL as label; `ship_mode` words a failed merge as in a ship's land (spec 295)."""
    base = base_ref.removeprefix("origin/")
    pre = _git(repo, run, "rev-parse", "HEAD", check=True).stdout.strip()
    paths: list[str] = []
    extra: list[str] = []
    mbase = _git(repo, run, "merge-base", "HEAD", base_ref).stdout.strip()
    try:
        res = _git(repo, run, "merge", "--no-ff", "--no-commit", base_ref)
        merging = _git(repo, run, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0
        unmerged = [p for p in _git(repo, run, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() if p]
        if res.returncode not in (0, 1) or (res.returncode == 1 and not unmerged):
            raise _human(label, base, f"git merge failed: {_last_line(res)}", ship_mode)
        if not merging:
            raise _human(label, base, f"{into} already contains {base}", ship_mode)
        for p in take_theirs:
            if _git(repo, run, "cat-file", "-e", f"{base_ref}:{p}").returncode == 0:
                _git(repo, run, "checkout", base_ref, "--", p, check=True)     # also stages it
            else:
                _git(repo, run, "rm", "-q", "--ignore-unmatch", "--", p, check=True)
        if take_theirs:
            unmerged = _unmerged(repo, run)
        for prefix in keep_ours:
            _git(repo, run, "checkout", "HEAD", "--", prefix)
            _git(repo, run, "add", "--", prefix)
        if keep_ours:
            unmerged = [p for p in _git(repo, run, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() if p]
        settled = _settle_own(repo, run, own_spec, unmerged)
        unmerged = [p for p in unmerged if p not in settled]
        others = [p for p in unmerged if p not in GENERATED and not land_resolve.handles(p)]
        if others:
            raise Unresolvable(f"{label} conflicts with {base} in {', '.join(others)}: rebase is a human decision",
                               hint="resolve the conflict on the branch, then run the land again", paths=others)
        ctx = land_resolve.Context(
            base=mbase, ours=pre, theirs=base_ref,
            changed=[p for p in _git(repo, run, "diff", "--name-only", mbase, pre).stdout.splitlines() if p],
            next_adr=lambda: adr.next_number(repo))
        resolved_rules = False
        for p in unmerged:
            if p in GENERATED:
                why = _regenerate_file(repo, label, p, GENERATED[p], run)
                if why:
                    raise Unresolvable(f"{label} conflicts with {base} in {why}: rebase is a human decision",
                                       hint="resolve the conflict on the branch, then run the land again", paths=(p,))
            else:
                try:
                    out = land_resolve.resolve(repo, p, ctx, run)
                except land_resolve.Refused as e:
                    raise Unresolvable(f"{label} conflicts with {base} in {e}: rebase is a human decision",
                                       hint="resolve the conflict on the branch, then run the land again", paths=(p,)) from e
                for w in out.written:
                    _git(repo, run, "add", w, check=True)
                extra += out.lines
                resolved_rules = resolved_rules or p.startswith(land_resolve.RULES_DIR)
            paths.append(p)
        if resolved_rules:
            checked = rulescheck.check(repo)
            if not checked.ok:
                raise Unresolvable(f"{label} conflicts with {base} in the rule register: {checked.failures[0].message}: rebase is a human decision",
                                   hint="resolve the conflict on the branch, then run the land again",
                                   paths=[p for p in unmerged if p.startswith(land_resolve.RULES_DIR)])
        res = run(["git", *core.git_identity(repo), "commit", "-q", "-s", "--no-edit"], cwd=repo, check=False)
        if res.returncode != 0:
            raise PlatformError(f"committing the merge of {base} into {into} failed: {_last_line(res)}")
    except BaseException:
        _abort(repo, run)
        raise
    took = [f"took {', '.join(take_theirs)} from {base}"] if take_theirs else []
    done = [f"settled {', '.join(settled)} (spec 266)"] if settled else []
    if paths:
        return took + [f"regenerated {', '.join(paths)} after merging {base} into {into}"] + extra + done
    return took + [f"merged {base} into {into} without a conflict"] + done


def regenerate(repo: Path, url: str, watch: ship.CheckWatch, rounds: Rounds, run, mode: Mode = CATCH_UP) -> list[str]:
    """Merge the base into the PR branch, regenerate the generated files that conflict, commit (signed off), push (never
    forced) and wait for GitHub to show the new head. One line says what was done; `Unresolvable` stops the rest;
    `AlreadyMerged` when the pull request is merged already (#1488). In a ship's land (`mode.ship`, spec 295) local commits
    are carried by the push, a branch that contains the base is pushed, and no stop says "rebase is a human decision"."""
    ensure_open(repo, url)
    view = _view(repo, url, "headRefName,baseRefName")
    head, base = view.get("headRefName") or "", view.get("baseRefName") or "main"
    sm = mode.ship

    def human(why: str) -> Unresolvable:
        return _human(url, base, why, sm)
    rounds.used += 1
    if rounds.used > MAX_REGEN_ROUNDS:
        if sm:
            raise human(f"it still conflicts after {MAX_REGEN_ROUNDS} regeneration rounds")
        raise Unresolvable(f"{url} still conflicts with {base} after {MAX_REGEN_ROUNDS} regeneration rounds: rebase is a human decision",
                           hint="resolve the conflict on the branch, then run the land again")
    if not head:
        raise human("the pull request's branch could not be read")
    if dispatch_state.slug_of(repo) != merge_lock.slug_of(repo, url):
        raise human("this checkout is not the repository of the pull request")
    current = _git(repo, run, "branch", "--show-current").stdout.strip()
    if current != head:
        raise human(f"this checkout is on {current or 'no branch'}, not on {head}")
    if _git(repo, run, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise human("this checkout has uncommitted changes to tracked files")
    res = _git(repo, run, "fetch", "-q", "origin", base, head)
    if res.returncode != 0:
        raise PlatformError(f"fetching {base} and {head} failed: {_last_line(res)}", hint="run the land again")
    counts = _git(repo, run, "rev-list", "--left-right", "--count", f"HEAD...origin/{head}").stdout.split()
    ahead, behind = (int(counts[0]), int(counts[1])) if len(counts) == 2 and all(c.isdigit() for c in counts) else (0, 0)
    if ahead and not sm:
        raise human(f"{ahead} local commit(s) of {head} are not pushed")
    if behind and _git(repo, run, "merge", "-q", "--ff-only", f"origin/{head}").returncode != 0:
        raise human(f"the local {head} cannot follow origin/{head}")
    pre = _git(repo, run, "rev-parse", "HEAD", check=True).stdout.strip()

    contains = _contains(repo, run, f"origin/{base}")
    if contains and not (sm and ahead):
        raise human(f"{head} already contains {base}")
    merged = [] if contains else _merge_base(repo, f"origin/{base}", run, label=url, into=head, keep_ours=(), own_spec=mode.own_spec,
                                        ship_mode=sm)
    new = _git(repo, run, "rev-parse", "HEAD", check=True).stdout.strip()
    watch.expect_from_current()
    res = _git(repo, run, "push", "-q", "origin", head)
    if res.returncode != 0:
        _git(repo, run, "reset", "-q", "--hard", pre)
        raise PlatformError(f"pushing the regenerated merge of {url} failed: {_last_line(res)}",
                            hint="run the land again; the branch is back where it was")
    if not await_head(watch, new):
        raise PlatformError(f"GitHub does not show the pushed head {new[:7]} of {url} yet", hint="run the land again")
    n = f"round {rounds.used}/{MAX_REGEN_ROUNDS}"
    if contains:
        return [f"pushed {ahead} local commit(s) of {head} that already contain {base} ({n})"]
    return [f"{merged[0]} ({n})", *merged[1:]]


# ---------------- the fast lane and the record of a land (spec 220) ----------------

def _base_of(repo: Path, url: str) -> str:
    return _view(repo, url, "baseRefName").get("baseRefName") or "main"


def _scope_name(scope: e2e_gate.Scope) -> str:
    return "unknown" if scope.run is None else ("code" if scope.run else "docs")


def fast_lane(repo: Path, url: str, mode: Mode, stats: merge_lock.LandStats) -> Callable[[], bool] | None:
    """The predicate `merge_lock.held(fast_lane=)` asks when it finds a live claim: True when this land's own change is outside
    the e2e scope. None for a RELEASE land (AC-220.7), which queues behind a claim. The scope it found goes to `stats.scope`."""
    if not mode.catch_up:
        return None

    def outside() -> bool:
        scope = e2e_gate.change_scope(repo, url, _base_of(repo, url))
        stats.scope = _scope_name(scope)
        return scope.run is False
    return outside


def lock(repo: Path, url: str, slug: str, who: str, timeout: float, interval: float, mode: Mode = CATCH_UP):
    """`merge_lock.held` for a land of `url`: outside the e2e scope it merges while a claimant waits on its checks."""
    if not e2e_gate.workflows(repo):        # no e2e workflow: no claims, no fast lane, the lock as before
        return merge_lock.held(slug, who, timeout, interval)
    stats = merge_lock.LandStats()
    return merge_lock.held(slug, who, timeout, interval, fast_lane=fast_lane(repo, url, mode, stats), stats=stats)


def record_land(repo: Path, url: str, watch: ship.CheckWatch, hold: merge_lock.Hold | None, mode: Mode) -> None:
    """Add this land to the run record's `lands` list (AC-220.8). Never raises, never changes the result of the land."""
    try:
        if hold is None:
            return
        stats = hold.stats
        if stats.scope is None and e2e_gate.workflows(repo):
            stats.scope = _scope_name(e2e_gate.change_scope(repo, url, _base_of(repo, url)))
        m = re.search(r"/pull/(\d+)", url)
        item = {"pr": int(m.group(1)) if m else url, "mode": mode.name, "scope": stats.scope,
                "lock_wait_min": round(stats.lock_wait_s / 60, 1),
                "lock_wait_catch_up_min": round(stats.lock_wait_catch_up_s / 60, 1),
                "catch_up_min": round(stats.catch_up_s / 60, 1), "catch_up_e2e": stats.catch_up_e2e,
                "range_scope": stats.range_scope, "fast_lane": stats.fast_lane, "e2e_kept": stats.e2e_kept}
        runs.add_to(watch.run_id, "lands", item)
    except Exception:  # noqa: BLE001
        pass


# ---------------- the settle loop ----------------

def settle(repo: Path, url: str, watch: ship.CheckWatch, timeout: float, interval: float, rounds: Rounds, run,
           before_merge: Callable[[], tuple[bool, list[str]]] | None = None, mode: Mode = CATCH_UP,
           hold: merge_lock.Hold | None = None) -> Settled:
    """Inside the merge lock, after the first green: catch up with the base (CATCH_UP) or stop as `BaseMoved` (RELEASE), then
    merge on the head the checks were judged on. A conflict in a generated file is regenerated, a head that moved or a merge
    GitHub refuses is waited for (`MAX_REFUSALS` in one land), and nothing merges unchecked. With a `hold` (spec 220) the
    catch-up waits give the lock up under a claim, and the e2e run of a kept head is cancelled after the merge."""
    lines: list[str] = []
    updated = False
    try:
        while True:
            ensure_open(repo, url)        # #1488: auto-merge may have merged it while its checks ran
            try:
                caught = merge_lock.catch_up(repo, url, watch, timeout, interval, allow=mode.catch_up, hold=hold)
            except merge_lock.Behind as e:
                raise BaseMoved(url, e.base) from e
            except Unresolvable:
                raise
            except merge_lock.Conflict:
                ensure_open(repo, url)    # a merged pull request cannot be updated either
                if not mode.catch_up:
                    raise _base_moved(repo, url) from None
                if not mode.local:
                    raise _not_local(repo, url) from None
                lines += regenerate(repo, url, watch, rounds, run, mode)
                updated = True
                status, cs, failed, more = wait_green(repo, url, watch, timeout, interval, rounds, run, mode=mode)
                lines += more
                if status == "red":
                    return Settled("red", lines, cs, failed, updated=updated)
                continue
            lines += caught.lines
            updated = updated or caught.updated
            if caught.status == "red":
                return Settled("red", lines, caught.cs, caught.failed, updated=updated)
            if before_merge:
                ok, more = before_merge()
                lines += more
                if not ok:
                    return Settled("red", lines, updated=updated)
            watch.expected = {}                      # the green before this merge attempt met them
            kind, value = merge(repo, url, watch.head, run)
            if kind == "merged":
                cancelled = watch.cancel_runs(caught.kept) if caught.kept else []
                return Settled("merged", lines + [f"merged {url} (squash)"] + cancelled + cleanup(repo, url, run, local=mode.local), sha=value,
                               updated=updated, kept=bool(caught.kept))
            if kind in ("head-moved", "refused"):
                rounds.refused += 1
                rounds.reason = value if kind == "refused" else f"the head moved to {value[:7]}"
                if rounds.refused >= MAX_REFUSALS:
                    raise MergeRefused(rounds.reason)
                if kind == "head-moved":      # the AC-171.4 line, now counted
                    ship.say(f"  the head of {url} moved to {value[:7]} before the merge: waiting for its checks "
                             f"(refusal {rounds.refused}/{MAX_REFUSALS})")
                else:
                    ship.say(f"  merge of {url} refused ({rounds.reason}): waiting for the checks of its head "
                             f"(refusal {rounds.refused}/{MAX_REFUSALS})")
                updated = updated or kind == "head-moved"
            else:
                if not mode.catch_up:
                    raise _base_moved(repo, url)
                if not mode.local:
                    raise _not_local(repo, url)
                lines += regenerate(repo, url, watch, rounds, run, mode)
                updated = True
            status, cs, failed, more = wait_green(repo, url, watch, timeout, interval, rounds, run, mode=mode)
            lines += more
            if status == "red":
                return Settled("red", lines, cs, failed, updated=updated)
    except AlreadyMerged as e:
        return Settled("merged", lines + [f"{url} was merged on GitHub already"
                                          + (f" as {e.sha[:7]}" if e.sha else "") + ": nothing pushed to its branch"]
                       + cleanup(repo, url, run, local=mode.local), sha=e.sha, updated=updated)
