"""The detached test runs of a worktree (#1622): `cplat quiet test-fast` runs its suite in its own session, so killing the unit's
agent leaves devbox, uv, pytest and its workers running. Each run registers its process group and temporary folder in the
worktree's git dir; `reap` stops what is still registered when the unit ends and removes the folders."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import tempfile
import time
from pathlib import Path

import core

DIR = "cplat-test-runs"
GRACE = 3.0


def _dir(cwd: Path | str) -> Path | None:
    gd = core.git_dir(cwd)
    return gd / DIR if gd else None


def make_tmp() -> Path:
    """The temporary folder of one run: its `TMPDIR`."""
    base = Path(tempfile.gettempdir()) / f"cplat-test-{os.getpid()}"   # one per live process: runs on a host never share one
    shutil.rmtree(base, ignore_errors=True)                            # a leftover of a dead process with this pid
    base.mkdir(mode=0o700)
    return base


def register(cwd: Path | str, pgid: int, tmp: Path) -> Path | None:
    """The registry entry naming the run's process group and folder (None outside a git checkout)."""
    d = _dir(cwd)
    if d is None:
        return None
    d.mkdir(parents=True, exist_ok=True)
    entry = d / f"{pgid}.json"
    entry.write_text(json.dumps({"pgid": pgid, "tmp": str(tmp)}))
    return entry


def release(tmp: Path, entry: Path | None) -> None:
    """The run ended on its own: drop its folder and entry."""
    shutil.rmtree(tmp, ignore_errors=True)
    if entry is not None:
        entry.unlink(missing_ok=True)


def _alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def reap(cwd: Path | str) -> list[str]:
    """Stop every registered run of the worktree still alive (SIGTERM to the process group, SIGKILL after a short grace), remove
    its temporary folder and entry. Returns one line per run: what was stopped."""
    d = _dir(cwd)
    if d is None or not d.is_dir():
        return []
    lines = []
    for entry in sorted(d.glob("*.json")):
        try:
            data = json.loads(entry.read_text())
            pgid, tmp = int(data["pgid"]), str(data.get("tmp") or "")
        except (OSError, ValueError, KeyError, TypeError):
            entry.unlink(missing_ok=True)
            continue
        stopped = False
        if pgid > 1 and pgid != os.getpgrp() and _alive(pgid):
            stopped = True
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pgid, signal.SIGTERM)
            end = time.monotonic() + GRACE
            while _alive(pgid) and time.monotonic() < end:
                time.sleep(0.05)
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pgid, signal.SIGKILL)
        gone = bool(tmp) and Path(tmp).exists()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        entry.unlink(missing_ok=True)
        if stopped or gone:
            lines.append(f"stopped detached test run (process group {pgid})" + (f", removed {tmp}" if gone else ""))
    return lines
