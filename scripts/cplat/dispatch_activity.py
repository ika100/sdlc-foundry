"""Spec 272: the facts of one local unit the `dispatch status` table shows (design.md "Unit facts").

  title(unit, titles) -> str | None            the unit's recorded title, else the backlog title of its item
  tasks(worktree) -> {"done", "total"} | None  the `task:`/`batch:` rows of the unit's units file
  last_activity(unit) -> datetime | None       newest of the log write, the HEAD commit, the ship state and the units file
  wait(worktree) -> str | None                 the command of a recorded wait (ADR-082) that still runs
  quiet_minutes(unit, phase, now) -> int | None  minutes without activity when 30 or more; never for a paused unit or one in a wait

Read-only: nothing here writes a file, raises a need or sends a notification.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import core
import dispatch_state as ds
import units
import waits

QUIET_MINUTES = 30
GIT_TIMEOUT = 5
COUNTED = ("task:", "batch:")


def title(unit: dict, titles: dict[str, str]) -> str | None:
    return str(unit.get("title") or "") or titles.get(str(unit.get("item"))) or None


def tasks(worktree: Path | str) -> dict[str, int] | None:
    try:
        rows = units.rows(Path(worktree))
    except Exception:  # noqa: BLE001  (a broken units file must not break status)
        return None
    ids: set[str] = set()
    done: set[str] = set()
    for r in rows:
        rid = str(r["id"]).strip()
        if not rid.startswith(COUNTED):
            continue
        for one in rid.split(":", 1)[1].split(","):
            one = one.strip()
            if one:
                ids.add(one)
                if r["status"] == "done":
                    done.add(one)
    return {"done": len(done), "total": len(ids)} if ids else None


def _mtime(path: Path) -> dt.datetime | None:
    try:
        return dt.datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


def _commit_time(worktree: Path) -> dt.datetime | None:
    try:
        p = core.run(["git", "-C", str(worktree), "log", "-1", "--format=%ct"], check=False, timeout=GIT_TIMEOUT)
        return dt.datetime.fromtimestamp(int(p.stdout.strip())) if p.returncode == 0 else None
    except Exception:  # noqa: BLE001  (a failing source is skipped)
        return None


def last_activity(unit: dict) -> dt.datetime | None:
    found: list[dt.datetime | None] = []
    if unit.get("log"):
        found.append(_mtime(Path(str(unit["log"]))))
    wt = unit.get("worktree")
    if wt:
        found.append(_commit_time(Path(str(wt))))
        try:
            gd = core.git_dir(Path(str(wt)))
        except (OSError, core.PlatformError):
            gd = None
        if gd is not None:
            found += [_mtime(gd / "cplat-ship.json"), _mtime(gd / "cplat-units.json")]
    return max((t for t in found if t is not None), default=None)


def wait(worktree: Path | str) -> str | None:
    try:
        return next(iter(waits.live(Path(worktree), prune=False)), None)
    except Exception:  # noqa: BLE001  (an unreadable mark is no wait)
        return None


def quiet_minutes(unit: dict, phase: str | None, now: dt.datetime | None = None) -> int | None:
    if str(phase or "").startswith("paused") or unit.get("status") == "paused":
        return None
    wt = unit.get("worktree")
    if wt and wait(wt):
        return None
    last = last_activity(unit)
    if last is None:
        return None
    minutes = int(((now or ds.now()) - last).total_seconds() // 60)
    return minutes if minutes >= QUIET_MINUTES else None

