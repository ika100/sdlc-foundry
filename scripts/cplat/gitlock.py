"""A stale git `index.lock` (#1155, #1425): an empty lock that a killed git left behind stops every later git call in its
worktree with "Unable to create '…/index.lock': File exists" until a person deletes it. `core.run` asks `stale_lock` after a
failed git call and, for a lock that is empty, older than STALE_LOCK_SECONDS and open in no process, removes it and runs the
call once more. A non-empty, young or held lock is never touched: it may belong to a git process that is still writing."""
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
