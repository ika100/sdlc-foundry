"""#1622: at most `slots` units land at once, and a unit's end stops the detached test runs it left behind."""
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import dispatch_state as ds
import dispatch_units as du
import dispatch_view
import detached_runs as test_runs
from dispatch_world import world  # noqa: F401  (fixture)
from test_dispatch_units import SLUG, begin, env, policy  # noqa: F401  (fixtures and helpers)


def test_a_unit_beyond_the_land_bound_waits_with_a_reason(env, monkeypatch):
    res = begin(env, mode="wait")
    wt = res.unit["worktree"]
    monkeypatch.setattr(du, "observe", lambda repo, slug, unit: du.Obs("land", pr="https://x/pull/1"))
    started = []
    monkeypatch.setattr(du, "_start_land", lambda repo, unit, pr: started.append(unit["unit"]) or [])
    step = du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env), land_room=lambda: False)
    unit = ds.read_unit(wt)
    assert started == [] and "waits to land" in step.lines[0] and unit["status"] == "running"
    assert dispatch_view._phase(unit) == "waits to land"        # not counted as landing in `status`
    du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env), land_room=lambda: True)
    assert started == [unit["unit"]] and not ds.read_unit(wt).get("land_wait")


def _sleeper(tmp: Path):
    """A process group like a detached test run: a shell and its child, both sleeping, in a session of their own."""
    return subprocess.Popen([sys.executable, "-c", "import subprocess,signal; subprocess.Popen(['sleep','60']); signal.pause()"],
                            start_new_session=True, env={**os.environ, "TMPDIR": str(tmp)})


def test_a_unit_that_ends_stops_its_detached_test_runs_and_removes_their_folders(env):
    res = begin(env, mode="now", then="escalate", reason="escalated: tests keep failing")
    env.wait_ended("issue-1.1")
    wt = res.unit["worktree"]
    tmp = test_runs.make_tmp()
    (tmp / "scratch").write_text("x")
    proc = _sleeper(tmp)
    test_runs.register(wt, proc.pid, tmp)
    assert test_runs._alive(proc.pid)
    threading.Thread(target=proc.wait, daemon=True).start()       # the real parent is gone; here a zombie would look alive
    du.advance(env.repo, SLUG, ds.read_unit(wt), policy(env))
    proc.wait(timeout=10)
    assert not test_runs._alive(proc.pid) and not tmp.exists()
    assert not list((Path(ds.unit_git_dir(wt)) / test_runs.DIR).glob("*.json"))
    log = Path(res.unit["log"]).read_text()
    assert f"stopped detached test run (process group {proc.pid})" in log and str(tmp) in log


def test_reap_with_nothing_registered_says_nothing(env):
    res = begin(env, mode="wait")
    assert test_runs.reap(res.unit["worktree"]) == []
