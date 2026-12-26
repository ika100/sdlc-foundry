"""A stale git `index.lock` (#1155, #1425): an empty lock that a killed git left behind stops every later git call in its
worktree with "Unable to create '…/index.lock': File exists" until a person deletes it. `core.run` asks `stale_lock` after a
failed git call and, for a lock that is empty, older than STALE_LOCK_SECONDS and open in no process, removes it and runs the
call once more. A non-empty, young or held lock is never touched: it may belong to a git process that is still writing.
A lock in the shared git dir (a ref or `packed-refs`, held by another unit's git, spec 270) is not removed but waited out:
`shared_lock` names it and `core.run` tries again for up to SHARED_LOCK_MAX_WAIT seconds."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STALE_LOCK_SECONDS = 60.0
_LOCK_PATH = re.compile(r"Unable to create '([^']*index\.lock)'")
SHARED_LOCK_MAX_WAIT = 30.0
_ANY_LOCK = re.compile(r"Unable to create '([^']*\.lock)'")
_REF_LOCK = re.compile(r"cannot lock ref '([^']*)'")


def _git_running() -> bool:
    """True while any `git` process runs (`ps`), the fallback without `lsof`; a failed `ps` counts as running."""
    try:
        p = subprocess.run(["ps", "-ww", "-axo", "comm="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return True
    if p.returncode != 0:
        return True
    return any(os.path.basename(line.strip()) == "git" or os.path.basename(line.strip()).startswith("git-")
               for line in p.stdout.splitlines())


def lock_held(lock: Path) -> bool:
    """True while a process has the lock open (`lsof`); without `lsof`, while any git process runs. In doubt: held."""
    if not shutil.which("lsof"):
        return _git_running()
    try:
        p = subprocess.run(["lsof", "--", str(lock)], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return True
    return bool(p.stdout.strip())


def stale_lock(said: str, cwd: Path | str | None = None) -> Path | None:
    """The `index.lock` a failed git call names when it is empty, older than STALE_LOCK_SECONDS and held by no process."""
    m = _LOCK_PATH.search(said or "")
    if not m:
        return None
    lock = Path(m.group(1))
    if not lock.is_absolute():
        lock = Path(cwd or ".") / lock
    try:
        st = lock.stat()
    except OSError:
        return None
    if st.st_size != 0 or time.time() - st.st_mtime < STALE_LOCK_SECONDS:
        return None
    return None if lock_held(lock) else lock


def remove(lock: Path, cmd: list[str]) -> None:
    """Remove the stale lock and say so in one line."""
    lock.unlink(missing_ok=True)
    del cmd  # the command line may carry a token; the message names only the lock
    print(f"removed the stale empty {lock} (no process holds it); running the git call again",
          file=sys.stderr, flush=True)


def git_dir(cwd: Path | str) -> Path | None:
    """The worktree's own git dir (`.git/worktrees/<name>` in a linked worktree), or None outside a repository."""
    try:
        p = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None


def _is_common_dir(own: Path, cwd: Path | str) -> bool:
    """True when `own` is also the shared git dir (the main worktree): its refs are shared, so no lock there is private."""
    try:
        p = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd, capture_output=True,
                           text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return p.returncode == 0 and os.path.realpath(p.stdout.strip()) == os.path.realpath(own)


def shared_lock(said: str, cwd: Path | str | None = None) -> str | None:
    """The ref or lock path of a lock in the SHARED git dir (a ref, `packed-refs.lock`) that a failed git call names, or None.
    A lock inside the worktree's own git dir and an `index.lock` are not shared: the #1155/#1605 handling owns them."""
    text = said or ""
    m = _ANY_LOCK.search(text)
    if m:
        lock = Path(m.group(1))
        if lock.name == "index.lock":
            return None
        if not lock.is_absolute():
            lock = Path(cwd or ".") / lock
        own = git_dir(cwd or ".")
        if own is not None and not _is_common_dir(own, cwd or ".") and Path(os.path.realpath(lock)).is_relative_to(os.path.realpath(own)):
            return None
        return str(lock)
    r = _REF_LOCK.search(text)
    return r.group(1) if r else None


def git_active_in(cwd: Path | str) -> bool:
    """True while a live git process has `cwd` (the worktree or below) as its working directory. Without `lsof`, or when it
    fails: any running git counts (in doubt: active)."""
    if not shutil.which("lsof"):
        return _git_running()
    try:
        p = subprocess.run(["lsof", "-a", "-c", "git", "-d", "cwd", "-Fn"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return True
    root = os.path.realpath(cwd)
    paths = [os.path.realpath(line[1:]) for line in p.stdout.splitlines() if line.startswith("n")]
    return any(x == root or x.startswith(root + os.sep) for x in paths)


def clear(cwd: Path | str, why: str) -> bool:
    """Remove an empty `index.lock` in the git dir of the worktree `cwd` that no live git process holds: the lock a command
    killed on a timeout left behind, or one found before a git write. A non-empty lock, or one a live git holds, stays and is
    said so (#1605). True when a lock was removed."""
    gd = git_dir(cwd)
    if gd is None:
        return False
    lock = gd / "index.lock"
    try:
        size = lock.stat().st_size
    except OSError:
        return False
    if size != 0:
        print(f"{lock} is not empty ({why}): left alone", file=sys.stderr, flush=True)
        return False
    if git_active_in(cwd) or lock_held(lock):
        print(f"{lock} is held by a live git process ({why}): left alone", file=sys.stderr, flush=True)
        return False
    lock.unlink(missing_ok=True)
    print(f"removed the stale empty {lock} ({why}; no live git process holds it)", file=sys.stderr, flush=True)
    return True
