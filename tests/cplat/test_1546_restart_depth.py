"""#1546: the dispatcher loop's self-restart never nests a waiting process above the live loop.

`os.execv` keeps the process id, so the `uv run` that started the loop keeps waiting for it. A fake process table models that:
executing the interpreter replaces the loop in place; executing anything else (`uv-script.sh`, i.e. a new `uv run`) turns the loop
into one more waiting parent with a new loop below it. The loop body is replaced; the lock, the signal handlers, the restart and
the detached start are the real ones, on a temporary state home.
"""
import fcntl
import os
import signal
import sys

import pytest

import detached
import dispatch
import dispatch_platform
import dispatch_state as ds

EPHEMERAL = "/home/u/.cache/uv/archive-v0/AbC123/bin/python"


class Restarted(Exception):
    """The fake execv's way back to the test: the process image was replaced."""


class Procs:
    def __init__(self, slug):
        self.slug = slug
        self.chain = ["uv run", "loop"]      # the processes from the starting `uv run` down to the live loop
        self.execs = []

    def execv(self, path, argv):
        assert not ds.loop_alive(self.slug), "the lock is released before the new process starts (#1108)"
        self.execs.append(argv)
        if path == sys.executable:
            self.chain[-1] = "loop"          # same pid, new image: nothing new above it
        else:
            self.chain[-1] = "uv run"        # the loop became a `uv run` that waits for a new loop
            self.chain.append("loop")
        raise Restarted


@pytest.fixture()
def world(monkeypatch, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    slug = ds.slug_of(repo)
    procs = Procs(slug)
    monkeypatch.setattr(sys, "executable", EPHEMERAL)
    monkeypatch.setattr(dispatch, "execv", procs.execv)
    monkeypatch.setattr(dispatch.dispatch_policy, "load", lambda *a, **k: object())
    return repo, slug, procs


def _restarts(repo, n):
    for _ in range(n):
        with pytest.raises(Restarted):
            dispatch._start(repo, once=False)


def test_many_restarts_keep_one_uv_run_above_the_loop(world, monkeypatch):
    repo, _slug, procs = world
    monkeypatch.setattr(dispatch, "_loop", lambda *a: True)
    _restarts(repo, 6)
    assert procs.chain == ["uv run", "loop"]
    assert len(procs.execs) == 6
    assert all(argv[0] == EPHEMERAL and argv[2:] == ["dispatch", "start", "--repo", str(repo)] for argv in procs.execs)


def test_a_stable_interpreter_restarts_in_place_whatever_the_requirements(world, monkeypatch):
    repo, _slug, procs = world
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    monkeypatch.setattr(detached, "STARTED_WITH", "requirements of an older version")
    monkeypatch.setattr(dispatch, "_loop", lambda *a: True)
    _restarts(repo, 3)
    assert procs.chain == ["uv run", "loop"]


def test_changed_requirements_start_a_fresh_loop_detached_and_end_this_one(world, monkeypatch):
    repo, slug, procs = world
    monkeypatch.setattr(detached, "STARTED_WITH", "requirements of an older version")
    monkeypatch.setattr(dispatch, "_loop", lambda *a: True)
    held, spawned = [], []

    def spawn(repo_, log):
        assert not ds.loop_alive(slug), "the old loop released the lock before the new one starts"
        spawned.append(repo_)
        f = open(ds.loop_lock_path(slug), "a+")      # the new loop takes the lock
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.append(f)
        return 4242

    monkeypatch.setattr(dispatch, "spawn_loop", spawn)
    try:
        assert dispatch._start(repo, once=False) == 0     # returns: its `uv run` ends with it
        assert spawned == [repo] and procs.execs == []
        assert procs.chain == ["uv run", "loop"]          # this chain ends; the new loop has its own `uv run`
    finally:
        for f in held:
            f.close()


def test_the_requirements_key_follows_the_script_block(tmp_path):
    script = tmp_path / "s.py"
    script.write_text('# /// script\n# dependencies = ["pyyaml"]\n# ///\nprint(1)\n')
    a = detached.requirements_key(script)
    script.write_text('# /// script\n# dependencies = ["pyyaml"]\n# ///\nprint(2)\n')
    assert detached.requirements_key(script) == a                # code changes alone keep the environment
    script.write_text('# /// script\n# dependencies = ["pyyaml", "httpx"]\n# ///\nprint(2)\n')
    assert detached.requirements_key(script) != a
    assert detached.STARTED_WITH == detached.requirements_key()  # this process: the cplat.py it was started from


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_a_signal_stops_the_loop_without_a_restart(world, monkeypatch, signum):
    """SIGTERM/SIGINT stop the loop cleanly, even when the checkout moved in the same cycle: no restart, the lock is free."""
    repo, slug, procs = world
    commits = iter(["a", "b", "b", "b"])
    monkeypatch.setattr(dispatch_platform, "state", lambda repo, fetch=False: dict(commit=next(commits)))
    monkeypatch.setattr(dispatch, "_live_pids", lambda repo, slug: set())
    monkeypatch.setattr(dispatch, "_cycle", lambda *a, **k: os.kill(os.getpid(), signum))
    before = signal.getsignal(signum)
    assert dispatch._start(repo, once=False) == 0
    assert procs.execs == [] and not ds.loop_alive(slug)
    assert signal.getsignal(signum) is before


def test_a_pause_holds_across_restarts(world, monkeypatch):
    """Steering lives on disk: a pause set before a restart is what every restarted loop reads."""
    repo, slug, procs = world
    seen = []

    def loop(repo_, slug_, policy, stop):
        seen.append(ds.load(slug_)["steering"]["paused"])
        return True

    monkeypatch.setattr(dispatch, "_loop", loop)
    _restarts(repo, 1)
    ds.pause(slug)
    _restarts(repo, 3)
    assert seen == [None, "pause", "pause", "pause"]
    assert procs.chain == ["uv run", "loop"]
