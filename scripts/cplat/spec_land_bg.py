"""The background land of a spec PR (spec 254).

`start` runs one detached `cplat spec land <id> --background` (CI wait and merge) after the foreground has published the spec PR, and
writes a record in the checkout's git dir (`record_path`): spec, PR number and url, branch, `head` (the commit pushed), `ac_hash` of
the criteria it landed, pid, log and start time, plus `stopped` after a stop. `start`, `stop`, `unchanged` and the foreground recovery
write the record; `clear` and a successful join delete it. No merged state ever comes from the record: `status` derives it from GitHub
(`pr_state`), the process (`alive`) and its log. `spec_pr`, `spec`, the join and `cplat next` read the land only through this module.
"""
from __future__ import annotations

import datetime as dt
import os
import signal
import subprocess
from pathlib import Path

import appship_driver
import appship_proc
import core
import detached
import dispatch_state
import headless
import needs
import spec as specmod
import sysrelease_waiter

DIR = "cplat-spec-land"
SWITCH = "CPLAT_SPEC_LAND_OVERLAP"
NO_RESULT = "the land process ended without a result"
CHANGED = "spec {id} changed while landing: approve it again"


def overlap_on() -> bool:
    return os.environ.get(SWITCH, "").strip() != "0"


def _dir(root: Path) -> Path | None:
    gd = core.git_dir(root)
    return gd / DIR if gd else None


def record_path(root: Path, spec_id: str) -> Path:
    gd = core.git_dir(root)
    if gd is None:
        raise core.PlatformError(f"{root} is not a git checkout")
    return gd / DIR / f"{spec_id}.json"


# ---------------- the seams ----------------

def spawn(argv: list[str], cwd: Path, log: Path) -> int:
    """Start `argv` (logical: `["cplat", ...]`) detached in `cwd`, output appended to `log`; returns its pid. Raises OSError."""
    env = {k: v for k, v in os.environ.items() if k not in appship_driver.SCRUBBED}
    cmd = [*detached.cplat_cmd(), *argv[1:]]
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        p = subprocess.Popen(detached.refuse_ephemeral(cmd), cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, start_new_session=True)
    return p.pid


def alive(pid: int | None) -> bool:
    return appship_proc.alive(pid, marker="spec land")


def pr_state(url: str) -> str | None:
    return sysrelease_waiter.pr_state(url)


def kill(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass


# ---------------- record ----------------

def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def start(root: Path, spec, info: dict) -> dict:
    """Start the background land of `spec` and record it; an OSError from `spawn` propagates and leaves no record."""
    now = dt.datetime.now()
    log = headless.log_dir(root) / f"{now:%Y-%m-%d_%H%M%S}-spec-land-{spec.id}.log"
    head = core.run(["git", "rev-parse", "HEAD"], cwd=root).stdout.strip()
    pid = spawn(["cplat", "spec", "land", spec.id, "--background"], root, log)
    rec = {"spec": spec.id, "pr": info["pr"], "url": info["url"], "branch": f"feature/{spec.id}", "head": head,
           "ac_hash": spec.ac_hash(), "pid": pid, "log": str(log), "started": now.isoformat(timespec="seconds")}
    dispatch_state.write_json(record_path(root, spec.id), rec)
    return rec


def load(root: Path, spec_id: str) -> dict | None:
    try:
        return dispatch_state.read_json(record_path(root, spec_id))
    except core.PlatformError:
        return None


def clear(root: Path, spec_id: str) -> None:
    try:
        record_path(root, spec_id).unlink(missing_ok=True)
    except (OSError, core.PlatformError):
        pass


def stop(root: Path, spec_id: str, reason: str) -> dict | None:
    """Stop the land: kill a live process, record why. None without a record."""
    rec = load(root, spec_id)
    if rec is None:
        return None
    pid = rec.get("pid")
    if pid and alive(pid):
        kill(pid)
    rec["stopped"] = {"at": _now(), "reason": reason}
    dispatch_state.write_json(record_path(root, spec_id), rec)
    return rec


def unchanged(root: Path, spec_id: str) -> tuple[bool, list[str]]:
    """The `before_merge` check: the spec is still approved, building or done (by its own ship) with the criteria the land started with."""
    rec = load(root, spec_id)
    try:
        s = specmod.find(root, spec_id)
        same = s.status in ("approved", "building", "done") and (rec is None or s.ac_hash() == rec.get("ac_hash"))
    except core.PlatformError:
        same = False
    if same:
        return True, []
    reason = CHANGED.format(id=spec_id)
    stop(root, spec_id, reason)
    return False, [f"STOPPED: {reason}"]


# ---------------- state ----------------

def last_result(log: str | None) -> str:
    out = sysrelease_waiter.last_result(log)
    return NO_RESULT if out == sysrelease_waiter.NO_RESULT else out


def status(root: Path, spec_id: str) -> dict:
    """`{"state": none | changed | merged | landing | not-merged | unknown, "reason", "url"}` with at most one `pr_state` call."""
    rec = load(root, spec_id)
    if rec is None:
        return {"state": "none", "reason": None, "url": None}
    url = rec.get("url")
    stopped = rec.get("stopped")
    if stopped:
        return {"state": "changed", "reason": (stopped or {}).get("reason"), "url": url}
    state = pr_state(str(url))
    if state == "merged":
        return {"state": "merged", "reason": None, "url": url}
    if alive(rec.get("pid")):
        return {"state": "landing", "reason": None, "url": url}
    if state in ("open", "closed"):
        return {"state": "not-merged", "reason": last_result(rec.get("log")), "url": url}
    return {"state": "unknown", "reason": None, "url": url}


def next_items(root: Path, slug: str) -> list[dict]:
    """One `cplat next` item per record whose land did not merge; never raises."""
    items: list[dict] = []
    try:
        d = _dir(root)
        files = sorted(d.glob("*.json")) if d and d.is_dir() else []
        for f in files:
            spec_id = f.stem
            st = status(root, spec_id)
            if st["state"] != "not-merged":
                continue
            rec = load(root, spec_id) or {}
            url = st["url"]
            n = int(spec_id.split("-", 1)[0])
            items.append({"id": f"spec-land:{slug}:{spec_id}", "kind": "spec-land", "stage": "Spec", "group": "stopped",
                          "object": needs._obj("spec", slug, spec=spec_id, url=url), "since": rec.get("started"),
                          "what": f"spec PR {url}", "reason": f"did not land: {st['reason']}",
                          "command": f"cplat spec land {spec_id}", "resume": f"/component:ship {n}",
                          "cwd_repo": slug, "consequence": None, "way_back": None})
    except Exception:  # noqa: BLE001  # a broken record never breaks `cplat next`
        return []
    return items
