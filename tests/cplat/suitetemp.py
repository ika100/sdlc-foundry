"""The temp folder of one suite run (`cplat-suite-*`, #1666) and the removal of the ones killed runs left behind.

A run holds the flock on `<folder>/.lock` while it lives. A killed run (SIGKILL, a closed terminal) never reaches its atexit
removal, and `runtemp` looks for orphans only inside the folder of the current run, so each new run removes its dead siblings.
"""
from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PREFIX = "cplat-suite-"
LOCK = ".lock"
NO_LOCK_AGE = 24 * 3600   # seconds; a folder without a lock may be a run that is just starting, or one of an older checkout


def create(base: Path) -> tuple[Path, int]:
    """A new folder in `base` and the descriptor that holds its lock. The lock appears under its name only when held."""
    own = Path(tempfile.mkdtemp(prefix=PREFIX, dir=base))
    fd = os.open(own / ".lock-new", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.rename(own / ".lock-new", own / LOCK)
    return own, fd


def sweep(base: Path) -> list[Path]:
    """Hand every folder of a dead run in `base` to a detached remover; never touch a live run. Errors skip the folder."""
    handed = []
    for folder in sorted(base.glob(PREFIX + "*")):
        fd = None
        try:
            if folder.is_symlink() or not folder.is_dir():
                continue
            try:
                fd = os.open(folder / LOCK, os.O_RDWR)
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)   # held: a live run, or another sweep's remover
            except FileNotFoundError:
                if time.time() - folder.stat().st_mtime < NO_LOCK_AGE:
                    continue
            _remove_detached(folder, fd)
            handed.append(folder)
        except OSError:
            continue
        finally:
            if fd is not None:
                os.close(fd)
    return handed


def _remove_detached(folder: Path, fd: int | None) -> None:
    """Gigabytes of small files take minutes to delete, so no run waits for it. The remover inherits the lock."""
    subprocess.Popen([sys.executable, "-I", str(Path(__file__).with_name("runtemp.py")), "--empty", str(folder)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, pass_fds=() if fd is None else (fd,))


def remove(folder: Path) -> None:
    """The run's own removal at exit; unlike a plain rmtree it also deletes read-only entries."""
    from runtemp import _force_remove   # late: pytest registers runtemp as a plugin and must import it first
    _force_remove(folder)
