"""Spec 272 acceptance tests: `cplat dispatch status --watch` (AC-272.8, and `--watch --all` of AC-272.6).

Contract: design.md "Command line". The seams are `dispatch.sleep`, `dispatch.isatty` and `dispatch.WATCH_EVERY`; Ctrl-C is a fake
pause function that raises KeyboardInterrupt. The world is the dispatcher world of spec 167.
"""
import re

import pytest

from dispatch_world import world  # noqa: F401  (fixture)
from support_272 import cycle, issues, loop_running, queue

CLEAR = "\x1b[H\x1b[2J"
BANNER = re.compile(r"every 30 s · updated \d\d:\d\d:\d\d · Ctrl-C to stop")


def _seams(mp, *, terminal=True, redraws=2):
    """The terminal seam, and a sleep that records its argument and raises Ctrl-C at the `redraws`-th call."""
    import dispatch
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) >= redraws:
            raise KeyboardInterrupt

    mp.setattr(dispatch, "isatty", lambda: terminal, raising=False)
    mp.setattr(dispatch, "sleep", sleep)
    return slept


def _tree(world):
    """Name, size and modification time of every file under the state home: what a read-only command leaves as it is."""
    return sorted((str(p.relative_to(world.state_home)), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in world.state_home.rglob("*") if p.is_file())


def _running(world, mp, slots=2, n=2):
    loop_running(mp)
    world.policy(slots=slots)
    issues(world, n)
    world.behave(mode="wait")
    cycle(world)


def test_watch_clears_the_screen_and_redraws_every_30_seconds_until_ctrl_c_ac_272_8(world, monkeypatch):  # AC-272.8
    import dispatch
    _running(world, monkeypatch)
    slept = _seams(monkeypatch, redraws=2)
    r = world.run("status", "--watch")
    assert r.rc == 0 and "Traceback" not in r.err, r
    assert dispatch.WATCH_EVERY == 30.0 and slept == [30.0, 30.0]
    assert r.out.startswith(CLEAR) and r.out.count(CLEAR) == 2
    first = r.out.split(CLEAR)[1].splitlines()
    assert BANNER.fullmatch(first[0]) and first[1] == ""
    assert first[2] == "dispatcher: running (pid 4321)"
    assert any(ln.startswith("today (") for ln in first)


def test_watch_writes_no_file_and_reads_neither_github_nor_a_model_ac_272_8(world, monkeypatch):  # AC-272.8
    _running(world, monkeypatch)
    slept = _seams(monkeypatch, redraws=3)
    before = (_tree(world), len(world.gh_calls()), len(world.claude_calls()), world.fingerprint())
    r = world.run("status", "--watch")
    assert r.rc == 0 and len(slept) == 3 and r.out.count(CLEAR) == 3, r
    assert (_tree(world), len(world.gh_calls()), len(world.claude_calls()), world.fingerprint()) == before


def test_watch_with_all_shows_every_queued_item_ac_272_6(world, monkeypatch):  # AC-272.6
    _running(world, monkeypatch, slots=1, n=13)
    _seams(monkeypatch, redraws=1)
    r = world.run("status", "--watch", "--all")
    assert r.rc == 0, r
    assert len(queue(r.out.splitlines())) == 12 and "more (" not in r.out


def test_watch_without_a_terminal_is_refused_ac_272_8(world, monkeypatch):  # AC-272.8
    _running(world, monkeypatch)
    slept = _seams(monkeypatch, terminal=False)
    r = world.run("status", "--watch")
    assert r.rc == 2 and r.out == "" and slept == []
    assert r.err.strip() == "ERROR: --watch needs a terminal (use cplat dispatch status or --json)"


@pytest.mark.parametrize("terminal", [True, False])
def test_watch_with_json_is_refused_first_ac_272_8(world, monkeypatch, terminal):  # AC-272.8
    _running(world, monkeypatch)
    slept = _seams(monkeypatch, terminal=terminal)
    r = world.run("status", "--watch", "--json")
    assert r.rc == 2 and r.out == "" and slept == []
    assert r.err.strip() == "ERROR: --watch cannot be combined with --json"
