"""#1899: what ended test runs leave on a dispatcher host, removed by the dispatcher.

  sweep_containers(run, now) -> [id]        remove testcontainers of runs that have ended
  sweep_tmp(keep, root, now) -> [Path]      remove empty `cplat-<10 hex>` folders of no existing worktree
  sweep(repo, slug, now) -> [line]          both, at most once in `INTERVAL` seconds; never raises

A testcontainer carries `org.testcontainers.session-id`, a random id of the process that started it, so the label says nothing about
the process itself. Its Ryuk container (`org.testcontainers.ryuk=true`, same session id) lives as long as that process does. A
container is removed only when no running Ryuk container names its session AND it started more than `MAX_AGE` ago (no test run lasts
that long): a live run, a run with Ryuk switched off, a container without the label and a container whose age cannot be read all stay.
"""
from __future__ import annotations

import contextlib
import os
import re
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import dispatch_backlog
import dispatch_isolation
import dispatch_state as ds

SESSION = "org.testcontainers.session-id"
RYUK = "org.testcontainers.ryuk"
MAX_AGE = 6 * 3600    # seconds
TMP_AGE = 3600        # an empty folder younger than this may belong to a unit that is just starting
INTERVAL = 600
_FOLDER = re.compile(r"cplat-[0-9a-f]{10}")
_last = 0.0


def _docker(args: list[str]) -> str | None:
    try:
        res = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def sweep_containers(run: Callable[[list[str]], str | None] = _docker, now: float | None = None) -> list[str]:
    """Remove the containers of ended runs; the ids removed. `run(args)` is the docker seam (stdout, None on failure)."""
    now = time.time() if now is None else now
    fmt = "{{.ID}}\t{{.Label \"%s\"}}\t{{.Label \"%s\"}}\t{{.State}}" % (SESSION, RYUK)
    text = run(["ps", "-a", "--no-trunc", "--filter", f"label={SESSION}", "--format", fmt])
    if not text:
        return []
    rows = [line.split("\t") for line in text.splitlines() if line.count("\t") == 3]
    live = {r[1] for r in rows if r[2] == "true" and r[3] == "running"}
    removed = []
    for cid, session, ryuk, _state in rows:
        if not session or ryuk == "true" or session in live:
            continue
        age = _age(run(["inspect", "--format", "{{.State.StartedAt}}", cid]), now)
        if age is None or age < MAX_AGE:
            continue
        if run(["rm", "-f", "-v", cid]) is not None:
            removed.append(cid)
    return removed


def _age(stamp: str | None, now: float) -> float | None:
    """Seconds since a time as `docker inspect` prints it (UTC, `2027-01-01T10:00:00.123Z`); None when unreadable or when the
    container never started (docker prints the year 0001 then)."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", (stamp or "").strip())
    if not m or m.group(1).startswith("0001-"):
        return None
    try:
        return now - datetime.fromisoformat(m.group(1)).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def sweep_tmp(keep: set[str], root: Path | str = "/tmp", now: float | None = None) -> list[Path]:
    """Remove the empty `cplat-<10 hex>` folders in `root` whose name is not in `keep` (the names of existing worktrees)."""
    now = time.time() if now is None else now
    removed = []
    try:
        entries = sorted(Path(root).iterdir())
    except OSError:
        return []
    for p in entries:
        if not _FOLDER.fullmatch(p.name) or p.name in keep:
            continue
        try:
            if p.is_symlink() or not p.is_dir() or now - p.stat().st_mtime < TMP_AGE:
                continue
            p.rmdir()                       # only an empty folder goes; a folder with content raises OSError
            removed.append(p)
        except OSError:
            continue
    return removed


def _worktree_names(repo: Path) -> set[str]:
    """Folder names of every worktree of this repo and of every dispatcher state on the host (other repos' units are live too)."""
    paths = [w["path"] for w in dispatch_backlog.worktrees(repo)] + [str(repo)]
    with contextlib.suppress(OSError):
        paths += [str(d) for d in (ds.state_root() / "dispatch").glob("*/worktrees/*") if d.is_dir()]
    return {dispatch_isolation.tmp_dir(p).name for p in paths}


def sweep(repo: Path | str, slug: str, now: float | None = None) -> list[str]:
    """Both sweeps, at most once in `INTERVAL` seconds; the lines to print. A failure is swallowed: this is housekeeping."""
    global _last
    if os.environ.get("CPLAT_NO_LEFTOVER_SWEEP"):    # the test suite: no test touches the containers of the host
        return []
    t = time.time() if now is None else now
    if t - _last < INTERVAL:
        return []
    _last = t
    lines: list[str] = []
    try:
        folders = sweep_tmp(_worktree_names(Path(repo)), dispatch_isolation.tmp_root(), t)
        if folders:
            lines.append(f"removed {len(folders)} empty temp folders of ended units")
        ids = sweep_containers(now=t)
        if ids:
            lines.append(f"removed {len(ids)} test containers of ended runs")
    except Exception:  # noqa: BLE001  housekeeping never stops the dispatcher
        return lines
    return lines
