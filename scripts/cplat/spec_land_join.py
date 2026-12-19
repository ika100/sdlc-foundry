"""The ship's join of the background spec land (spec 254, AC-254.5 to AC-254.8).

The ship pushes nothing to `feature/<id>` before the spec PR landed. `join` waits for the land, checks the spec on `origin/main`
is the approved one and merges `origin/main` into the branch (never a rebase, never a push). `guard` stops a step when the spec
changed while landing. A stop is a `Stopped` whose `reason` the ship prints as `STOPPED: <reason>`.
"""
from __future__ import annotations

import time
from pathlib import Path

import land_merge
import ship
import spec_land_bg as _bg      # not `bg`: the tests put their scripted seams on `spec_land_join.bg`
from core import PlatformError


class Stopped(PlatformError):
    """The ship stops here; `reason` is the text after `STOPPED: `."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class NotLanded(Stopped):
    pass


class SpecChanged(Stopped):
    pass


class BranchKept(Stopped):
    pass


class SpecDiffers(Stopped):
    pass


def guard(root: Path, spec_id: str) -> None:
    """Raise `SpecChanged` when the land was stopped because the spec changed; asks GitHub nothing."""
    rec = _bg.load(root, spec_id)
    stopped = (rec or {}).get("stopped")
    if stopped:
        raise SpecChanged(stopped.get("reason") or _bg.CHANGED.format(id=spec_id))


def _wait_merged(root: Path, spec_id: str, rec: dict, timeout: float, poll: float, sleep, lines: list[str]) -> str:
    """Poll the land until it merged; returns the url, `lines` gets the waiting line. Raises `SpecChanged` or `NotLanded`."""
    start = time.monotonic()
    slept = 0.0
    announced = False
    while True:
        st = _bg.status(root, spec_id)
        url = st["url"] or rec.get("url")
        state = st["state"]
        if state == "none":
            return ""
        if state == "changed":
            raise SpecChanged(st["reason"] or _bg.CHANGED.format(id=spec_id))
        if state == "merged":
            return str(url)
        if state == "not-merged":
            raise NotLanded(f"spec PR {url} did not land: {st['reason']}")
        if not announced:
            announced = True
            lines.append(f"waiting for spec PR {url} to land (log {rec.get('log')})")
        if max(time.monotonic() - start, slept) >= timeout:
            why = f"still landing after {timeout:g} s" if state == "landing" else (
                st["reason"] or f"its state is unknown after {timeout:g} s")
            raise NotLanded(f"spec PR {url} did not land: {why}")
        sleep(poll)
        slept += poll


def _branch_gone(root: Path, branch: str, wait: float, poll: float, sleep) -> bool:
    start = time.monotonic()
    slept = 0.0
    while True:
        r = ship.run(["git", "ls-remote", "--exit-code", "--heads", "origin", branch], cwd=root, check=False)
        if r.returncode != 0:
            return True
        if max(time.monotonic() - start, slept) >= wait:
            return False
        sleep(poll)
        slept += poll


def join(root: Path, spec_id: str, *, timeout: float = 3600, poll: float = 10, cleanup_wait: float = 60,
         sleep=time.sleep) -> list[str]:
    """Wait for the spec PR's land and merge `origin/main` into the feature branch; the lines saying what was done."""
    rec = _bg.load(root, spec_id)
    if rec is None:
        return []
    lines: list[str] = []
    url = _wait_merged(root, spec_id, rec, timeout, poll, sleep, lines)
    branch = rec.get("branch") or f"feature/{spec_id}"
    if not _branch_gone(root, branch, cleanup_wait, poll, sleep):
        raise BranchKept(f"spec PR {url} merged, but origin still has {branch} after 60 s")
    head = rec.get("head") or ""
    path = f"docs/specs/{spec_id}/spec.md"
    ship.run(["git", "fetch", "-q", "--prune", "origin", "main"], cwd=root)
    on_main = ship.run(["git", "rev-parse", f"origin/main:{path}"], cwd=root, check=False).stdout.strip()
    approved = ship.run(["git", "rev-parse", f"{head}:{path}"], cwd=root, check=False).stdout.strip()
    if not on_main or on_main != approved:
        raise SpecDiffers(f"spec {spec_id} on origin/main differs from the approved spec {head[:7]}")
    dirty = ship.run(["git", "status", "--porcelain", "-uno"], cwd=root).stdout.strip()
    if dirty:
        raise Stopped(f"{branch} has uncommitted changes: commit them, then run the step again")
    try:
        merged = land_merge.merge_base_into(root, "origin/main", ship.run, label=branch, keep_ours=(f"docs/specs/{spec_id}/",))
    except land_merge.Unresolvable as e:
        raise Stopped(str(e)) from e
    _bg.clear(root, spec_id)
    return [*lines, f"spec PR {url} landed; merged origin/main into {branch}", *merged]
