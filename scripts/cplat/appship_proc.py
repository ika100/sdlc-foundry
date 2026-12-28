"""Spec 155: a component repo of a system ship runs as its own `cplat headless "/component:ship <repo spec>"` process.

A subagent cannot start subagents, so a repo shipped by a subagent of the gitops session got no unit mode and no subagents of its
own (#560). Here every component repo gets the same headless run as a standalone `/component:ship`, started detached in
its clone and linked to the system ship by two variables: CPLAT_SYSTEM_DIR (the gitops clone; `component ship start` reads it
as `--system-dir`) and CPLAT_RUN_PARENT (the system ship's run: the repo's run is its child, so one budget covers both and
every token is counted once). The system ship state keeps {pid, log, started, starts} per repo; `spawn` and `alive` are the
seams tests replace.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import detached

CPLAT = Path(__file__).resolve().with_name("cplat.py")
MAX_STARTS = 2          # AC-155.5: a session that ends before its ship once more is started again, a second end escalates
REFUSED = "cplat-ship-refused.json"     # #1371: why `cplat component ship start` refused in a system ship's repo session


def command(spec_id: str) -> list[str]:
    """The repo's headless ship, with the plugin folders the system ship's own headless run was given (benchmarks)."""
    dirs = [d for d in os.environ.get("CPLAT_PLUGIN_DIRS", "").split(os.pathsep) if d]
    return [*detached.cplat_cmd(), "headless", *[a for d in dirs for a in ("--plugin-dir", d)], f"/component:ship {spec_id}"]


def spawn(clone: Path, spec_id: str, gitops: Path, parent_run: str | None, starts: int = 1,
          answer: str | None = None, context: str | None = None) -> dict:
    """Start the repo's headless ship detached from this process; returns its state entry. Raises OSError."""
    import headless
    log = headless.log_dir(clone) / f"{dt.datetime.now():%Y-%m-%d_%H%M%S}-system-ship.log"
    env = {**os.environ, "CPLAT_SYSTEM_DIR": str(gitops)}
    if parent_run:
        env["CPLAT_RUN_PARENT"] = parent_run
    env.pop("CPLAT_SHIP_ANSWER", None)
    env.pop("CPLAT_SYSTEM_DRIVER_RUN", None)     # spec 216: the repo session is not the driver
    if answer is not None:
        env["CPLAT_SHIP_ANSWER"] = answer
    if context:     # #1693: the system ship's --context reaches every repo session, so its `ship deploy` uses that cluster
        env["CPLAT_KUBE_CONTEXT"] = context
    with open(log, "ab") as out:
        p = subprocess.Popen(detached.refuse_ephemeral(command(spec_id)), cwd=clone, env=env, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, start_new_session=True)
    return {"pid": p.pid, "log": str(log), "started": dt.datetime.now().isoformat(timespec="seconds"), "starts": starts}


def alive(pid: int | None, marker: str = "headless") -> bool:
    """True while the process runs, or, once it has ended, while a process of the session it leads still runs `marker` (#1165):
    `spawn` starts a new session, and on uv's temporary Python the pid it records is the `uv run` wrapper whose child is the
    real process. A finished child of this process is reaped, so it does not count as running."""
    if not pid:
        return False
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        if done == pid:
            return _session_alive(pid, marker)
    except ChildProcessError:
        pass
    except OSError:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return _session_alive(pid, marker)
    except PermissionError:
        return True
    out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return out.returncode != 0 or marker in out.stdout      # a reused pid runs something else


def _session_alive(sid: int, marker: str) -> bool:
    """True while a process of the process group `sid` (the leader `spawn` started, now ended) runs `marker`. A pid is not
    given to a new process while a group of that id still has members, so a hit is a process of the spawned session."""
    try:
        os.killpg(sid, 0)
    except PermissionError:
        pass
    except OSError:
        return False
    out = subprocess.run(["ps", "-ww", "-A", "-o", "pgid=,stat=,command="], capture_output=True, text=True, check=False)
    for line in out.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0] == str(sid) and not parts[1].startswith("Z") and marker in parts[2]:
            return True
    return False


# ---------------- #1371: a refused `component ship start` ----------------

def _refused_file(clone: Path) -> Path | None:
    import core
    gd = core.git_dir(clone)
    return gd / REFUSED if gd else None


def record_refusal(clone: Path, message: str, hint: str | None) -> None:
    """In a system ship's repo session (CPLAT_SYSTEM_DIR set), keep why `component ship start` refused, so that the system
    ship escalates with that reason instead of "the session ended". Never raises."""
    try:
        if f := _refused_file(clone):
            f.write_text(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), "error": message, "hint": hint}) + "\n")
    except OSError:
        pass


def clear_refusal(clone: Path) -> None:
    try:
        if f := _refused_file(clone):
            f.unlink(missing_ok=True)
    except OSError:
        pass


def refusal(clone: Path, since: str | None) -> str | None:
    """The refusal recorded in the clone at or after `since` (the session's start), as one reason line; None without one."""
    try:
        f = _refused_file(clone)
        data = json.loads(f.read_text()) if f else None
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("error"):
        return None
    if since and str(data.get("at") or "") < since:
        return None
    hint = f"; fix: {data['hint']}" if data.get("hint") else ""
    return f"`cplat component ship start` refused: {data['error']}{hint}"
