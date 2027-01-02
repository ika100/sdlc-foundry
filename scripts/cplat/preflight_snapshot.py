"""The state of a repo before and after the preflight's probe session, and the clean-up of the probe's footprint (spec 297, AC-297.4).

`take` records what the probe could change, `clean_up` removes what only the probe can have left (agent worktrees under
`.claude/worktrees/`, their new branches, a changed project or local settings file) and `differences` names whatever is
still not as before. Nothing here resets a ref, the index or the stash, and the user and managed settings and Claude Code's
config file are only read."""
from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import core
import preflight_trust

WRITABLE = ("project", "local")      # the layers of the repo itself; the others are compared and never written


@dataclass
class Snapshot:
    worktrees: list[tuple[str, str]] = field(default_factory=list)     # (path, branch or "")
    refs: dict[str, str] = field(default_factory=dict)
    stash: str = ""
    head: str = ""
    head_ref: str = ""
    index: str = ""
    status: str = ""
    tree: str = ""
    layers: dict[str, tuple[str, Path, bytes | None]] = field(default_factory=dict)
    worktree_dir: bool = False
    trusted: frozenset[str] = frozenset()


def _git(repo: Path, *args: str) -> str:
    try:
        done = core.run(["git", "-C", str(repo), *args], check=False)
    except Exception:           # a missing folder or git: nothing to read
        return ""
    return done.stdout if done.returncode == 0 else ""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _worktrees(repo: Path) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for block in _git(repo, "worktree", "list", "--porcelain").split("\n\n"):
        path, branch = "", ""
        for line in block.splitlines():
            if line.startswith("worktree "):
                path = line[len("worktree "):]
            elif line.startswith("branch refs/heads/"):
                branch = line[len("branch refs/heads/"):]
        if path:
            out.append((str(Path(path).resolve()), branch))
    return out


def _refs(repo: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in _git(repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines():
        name, _, sha = line.partition(" ")
        if name:
            out[name] = sha
    return out


def _layers(repo: Path) -> dict[str, tuple[str, Path, bytes | None]]:
    import preflight        # preflight imports the probe step, which imports this module
    out: dict[str, tuple[str, Path, bytes | None]] = {}
    for name, path in preflight.layers(repo):
        try:
            data: bytes | None = path.read_bytes()
        except OSError:
            data = None
        out[name] = (name, path, data)
    return out


def _trusted() -> frozenset[str]:
    try:
        projects = json.loads(preflight_trust.config_file().read_text()).get("projects")
    except (OSError, ValueError, AttributeError):
        return frozenset()
    if not isinstance(projects, dict):
        return frozenset()
    return frozenset(k for k, v in projects.items() if isinstance(v, dict) and v.get("hasTrustDialogAccepted") is True)


def _worktree_root(repo: Path) -> Path:
    return repo / ".claude" / "worktrees"


def take(repo: Path) -> Snapshot:
    return Snapshot(
        worktrees=_worktrees(repo), refs=_refs(repo), stash=_git(repo, "stash", "list", "--format=%H"),
        head=_git(repo, "rev-parse", "HEAD").strip(), head_ref=_git(repo, "symbolic-ref", "-q", "HEAD").strip(),
        index=_sha(_git(repo, "ls-files", "--stage")),
        status=_sha(_git(repo, "ls-files", "-z", "--others", "--exclude-standard")),     # untracked files; a staged change is the index's
        tree=_sha(_git(repo, "diff", "--binary")),                                        # unstaged changes to tracked files
        layers=_layers(repo), worktree_dir=_worktree_root(repo).exists(), trusted=_trusted())


def _main_root(repo: Path) -> Path:
    """The agent worktree folder of the clone's main checkout: Claude Code puts agent worktrees there, also for a session that
    runs in a linked worktree. `git worktree list` names the main checkout first."""
    trees = _worktrees(repo)
    return _worktree_root(Path(trees[0][0])) if trees else _worktree_root(repo)


def clean_up(repo: Path, before: Snapshot, agents: Iterable[str] = ()) -> None:
    """Remove the probe's footprint. Never raises: the caller's `finally` must reach `differences`.

    `agents`: the worktrees of the probe's agents, as path or folder name. In the main checkout of a linked worktree only these
    are the probe's: other sessions of the clone keep their agent worktrees in the same folder."""
    try:
        root = _worktree_root(repo).resolve()
        main = _main_root(repo).resolve()
        mine = {str(main / Path(a).name) for a in agents}
        known = {p for p, _ in before.worktrees}
        gone: list[str] = []
        for path, branch in _worktrees(repo):
            if path in known or not (Path(path).is_relative_to(root) or (path in mine and Path(path).is_relative_to(main))):
                continue
            _git(repo, "worktree", "unlock", path)
            _git(repo, "worktree", "remove", "--force", path)
            if branch:
                gone.append(branch)
        _git(repo, "worktree", "prune")
        for branch in gone:
            if f"refs/heads/{branch}" not in before.refs:
                _git(repo, "branch", "-D", branch)
    except Exception:
        pass
    try:
        for name, path, data in _layers(repo).values():
            if name not in WRITABLE or data == before.layers[name][2]:
                continue
            try:
                if before.layers[name][2] is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(before.layers[name][2])
            except OSError:
                pass
    except Exception:
        pass
    try:
        folder = _worktree_root(repo)
        if not before.worktree_dir and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    except Exception:
        pass
    try:                        # a leftover folder of a removed worktree, when the folder was not there before
        folder = _worktree_root(repo)
        if not before.worktree_dir and folder.is_dir() and not _worktrees_under(repo, folder):
            shutil.rmtree(folder, ignore_errors=True)
    except Exception:
        pass


def _worktrees_under(repo: Path, folder: Path) -> list[str]:
    root = folder.resolve()
    return [p for p, _ in _worktrees(repo) if Path(p).is_relative_to(root)]


def differences(repo: Path, before: Snapshot) -> list[str]:
    """What is not as before, in words; `[]` when the repo is exactly as it was."""
    now = take(repo)
    out: list[str] = []
    if {p for p, _ in now.worktrees} != {p for p, _ in before.worktrees}:
        out.append("the worktree list")
    lost = any(r not in now.refs for r in before.refs)
    made = any(r not in before.refs for r in now.refs)
    if lost or made:
        out.append("the branch list")
    if now.stash != before.stash:
        out.append("the stash")
    if (now.head, now.head_ref) != (before.head, before.head_ref):
        out.append("HEAD")
    if now.index != before.index:
        out.append("the index")
    if now.status != before.status or now.tree != before.tree:
        out.append("the working tree")
    for name, (_, path, data) in before.layers.items():
        if now.layers[name][2] != data:
            out.append(f"{name} settings ({path})")
    if now.trusted != before.trusted:
        out.append("the trust record")
    if now.worktree_dir != before.worktree_dir:
        out.append("the worktree folder")
    return out
