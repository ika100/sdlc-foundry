"""#1165: the system ship driver behind a wrapper process (uv's `uv run` on the launcher's temporary Python).

Since #1157 `appship_driver.spawn` starts `detached.cplat_cmd()`, which on uv's temporary Python is `bash uv-script.sh cplat.py`:
bash execs `uv run`, whose child is the driver's Python. `spawn` records the wrapper's pid; the driver writes its own pid into
its progress file. The progress file must still count as the driver's (its session id is the recorded pid, since `spawn` starts
a new session), and a process of that session must count as alive whatever wrapper sits in between.
"""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

import appship_driver
import appship_proc
import appship_state
import appship_wait
import detached
from waiting import wait_for, wait_gone, wait_process

ROOT = Path(__file__).resolve().parents[2]
GITOPS_ID = "shop-gitops"
# The wrapper of uv: a parent that runs the real command as its child and does not exec it (the `; exit` keeps sh alive).
WRAPPER = ["/bin/sh", "-c", '"$@"; exit $?', "uv-wrapper"]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture()
def gitops(tmp_path, monkeypatch):
    """A gitops clone whose system ship run is in phase repos with its gitops entry running: the driver's first turn ends at
    the entry (the planned end of #1165)."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo = tmp_path / GITOPS_ID
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    st = {"spec": "001", "phase": "repos", "run_id": "run-1165",
          "repos": {GITOPS_ID: {"shape": "gitops-app", "state": "running", "clone": str(repo)}}}
    appship_state.state_path(repo).write_text(json.dumps(st))
    return repo


def _state(repo: Path) -> dict:
    return appship_state.load_state(repo) or {}


def _with_driver(repo: Path, driver: dict) -> dict:
    st = _state(repo)
    st["driver"] = driver
    appship_state.state_path(repo).write_text(json.dumps(st))
    return st


# ---------------- the progress file of a driver behind a wrapper ----------------

def test_a_progress_file_of_the_wrappers_child_counts_as_the_drivers(gitops):
    """The state holds the wrapper's pid, the file the driver's own pid and its session id (the wrapper's pid): it is read,
    so the planned end at the entry is an end, not a death."""
    st = _with_driver(gitops, {"pid": 4242, "log": "/l", "run_id": "run-1165", "starts": 1})
    end = {"kind": "entry", "id": GITOPS_ID, "worktree": str(gitops), "at": "2026-11-30T11:51:43"}
    appship_driver._write_progress(gitops, {"spec": "001", "run_id": "run-1165", "pid": 4243, "sid": 4242, "steps": [], "end": end})
    prog = appship_driver.progress(gitops, st)
    assert prog is not None and prog["end"]["kind"] == "entry"
    code, lines = appship_wait._result(st, prog, gitops)
    assert code == 0 and lines[0].startswith("ENTRY:"), lines


def test_a_progress_file_of_another_session_is_still_ignored(gitops):
    """A file left by an earlier driver (another pid, another session) stays ignored."""
    st = _with_driver(gitops, {"pid": 4242, "log": "/l", "run_id": "run-1165", "starts": 1})
    appship_driver._write_progress(gitops, {"spec": "001", "pid": 5000, "sid": 5000, "steps": [], "end": {"kind": "entry"}})
    assert appship_driver.progress(gitops, st) is None


def test_the_driver_writes_its_session_id(gitops):
    """The driver's progress file names the session it runs in, next to its own pid."""
    _with_driver(gitops, {"pid": os.getpid(), "log": None, "run_id": "run-1165", "starts": 1})
    appship_driver._Loop(gitops, _state(gitops))
    data = json.loads(appship_driver.progress_path(gitops).read_text())
    assert data["pid"] == os.getpid() and data["sid"] == os.getsid(0)


# ---------------- real processes: a wrapper whose child is the real driver ----------------

def test_the_real_driver_behind_a_wrapper_ends_at_the_entry(gitops, monkeypatch):
    """`spawn` starts the real `cplat system ship drive --loop` behind a wrapper parent (as `uv run` is on uv's temporary
    Python). The driver ends at the entry; the wait reads ENTRY, and `drive` after it starts a first driver again (starts 1),
    never the second start that escalated the run in journey 30."""
    monkeypatch.setattr(detached, "cplat_cmd", lambda: [*WRAPPER, sys.executable, str(detached.CPLAT)])
    monkeypatch.setattr(detached, "refuse_ephemeral", lambda cmd: cmd)   # the suite itself may run on uv's temporary Python
    monkeypatch.setattr(appship_proc, "alive", appship_proc.REAL_ALIVE)
    rec = appship_driver.spawn(gitops, "run-1165", 1)
    _with_driver(gitops, rec)
    wait_gone(rec["pid"], timeout=60)
    prog = json.loads(appship_driver.progress_path(gitops).read_text())
    assert prog["pid"] != rec["pid"], "the wrapper ran the driver as its child"
    assert prog["sid"] == rec["pid"]
    st = _state(gitops)
    seen = appship_driver.progress(gitops, st)
    assert seen is not None and seen["end"]["kind"] == "entry", Path(rec["log"]).read_text()
    code, lines = appship_wait._result(st, seen, gitops)
    assert code == 0 and lines[0] == f"ENTRY: {GITOPS_ID} in {gitops}", lines
    started = []
    monkeypatch.setattr(appship_driver, "spawn", lambda g, r, n: started.append(n) or {**rec, "starts": n})
    assert appship_driver.drive(gitops) == 0
    assert started == [1] and not _state(gitops).get("escalated")


def test_a_driver_whose_wrapper_died_still_counts_as_alive(monkeypatch):
    """The wrapper is killed, its child (the real process) runs on: the recorded pid's session still runs it, so it is alive;
    once the child ends too, it is not."""
    monkeypatch.setattr(appship_proc, "alive", appship_proc.REAL_ALIVE)   # conftest replaces it for every test
    child = [sys.executable, "-c", "import signal; signal.pause()", "drive", "--loop"]
    p = subprocess.Popen([*WRAPPER, *child], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    try:
        wait_for(lambda: _children(p.pid), timeout=30, what="the wrapper's child")
        os.kill(p.pid, signal.SIGKILL)
        wait_process(p, timeout=30)
        assert appship_driver.alive(p.pid), "the driver runs on in the wrapper's session"
        assert not appship_proc.alive(p.pid, marker="no-such-marker")
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    wait_for(lambda: not appship_driver.alive(p.pid), timeout=30, what="the session to end")


def _children(pid: int) -> list[str]:
    out = subprocess.run(["ps", "-A", "-o", "ppid=,pid="], capture_output=True, text=True, check=False).stdout
    return [ln.split()[1] for ln in out.splitlines() if ln.split() and ln.split()[0] == str(pid)]
