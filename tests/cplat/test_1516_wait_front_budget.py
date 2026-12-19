"""#1516: under `cplat headless` the caller of a detached wait leaves before Claude Code's 10-minute Bash limit.

Claude Code moves a foreground call to the background at 10 minutes and kills its process tree 10 minutes later, the detached
child with it (spec 249's land lost its result that way). The caller now leaves after `waitdetach.FRONT_SECONDS` with a
`TIMEOUT:` line and exit 2; the child runs on; the next call with the same argv follows it, or prints its result once it ended.

Seams: `waitdetach.FRONT_SECONDS` (lowered), `detached.cplat_cmd` (a fake child that runs until the test releases it and records
its result as the real child does).
"""
import contextlib
import io
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

import detached
import waitdetach
from waiting import poll_pause, wait_for

CPLAT_DIR = Path(__file__).resolve().parents[2] / "scripts" / "cplat"
ARGV = ["component", "ship", "land"]

FAKE_CHILD = """
import os, sys, time
sys.path.insert(0, {cplat_dir!r})
import waitdetach
print("running devbox run ci before pushing", flush=True)
while not os.path.exists(os.environ["FAKE_RELEASE"]):
    time.sleep(0.05)  # fake-delay: the child runs until the test releases it
print("merged PR #7", flush=True)
waitdetach.finish_child(os.environ["CPLAT_WAIT_CHILD"], 0, sys.argv[1:])
"""


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    r = tmp_path / "shop-api"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
    monkeypatch.chdir(r)
    return r


@pytest.fixture()
def child(tmp_path, monkeypatch):
    script = tmp_path / "fake_child.py"
    script.write_text(FAKE_CHILD.format(cplat_dir=str(CPLAT_DIR)))
    release = tmp_path / "release"
    monkeypatch.setenv("FAKE_RELEASE", str(release))
    monkeypatch.setenv("CPLAT_HEADLESS", "1")
    monkeypatch.delenv("CPLAT_WAIT_CHILD", raising=False)
    monkeypatch.setattr(detached, "cplat_cmd", lambda: [sys.executable, str(script)])
    monkeypatch.setattr(detached, "refuse_ephemeral", lambda cmd: cmd)     # the test's Python outlives the fake child
    monkeypatch.setattr(waitdetach, "FRONT_SECONDS", 0.5)
    monkeypatch.setattr(waitdetach, "pause", poll_pause)
    yield release
    release.write_text("")
    folder = waitdetach.folder(Path.cwd())
    for f in folder.glob("*.json") if folder and folder.is_dir() else []:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            pid = int(json.loads(f.read_text())["pid"])
            os.killpg(pid, signal.SIGKILL)


def call(argv=ARGV):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = waitdetach.front(list(argv))
    return rc, out.getvalue()


def records(repo):
    return sorted(f for f in waitdetach.folder(repo).glob("*.json") if not f.name.endswith(".result.json"))


def test_the_caller_leaves_with_a_timeout_line_and_the_child_runs_on(repo, child):
    rc, out = call()
    assert rc == 2, out
    assert "running devbox run ci before pushing" in out
    timeout = [ln for ln in out.splitlines() if ln.startswith("TIMEOUT:")]
    assert len(timeout) == 1 and "cplat component ship land" in timeout[0] and "same command again" in timeout[0]  # interface: the wait's command name
    (alive,) = waitdetach.alive(repo)
    assert alive.command == "cplat component ship land"  # interface: the wait's command name


def test_the_next_call_follows_the_running_child_and_then_prints_its_result(repo, child):
    assert call()[0] == 2
    (first,) = records(repo)
    rc, out = call()                                     # still running: joins, starts no second child
    assert rc == 2 and records(repo) == [first], out
    child.write_text("")
    wait_for(lambda: not waitdetach.alive(repo), what="the child's end")
    rc, out = call()                                     # it ended after both callers left: its result, no new run
    assert rc == 0, out
    assert "merged PR #7" in out and "TIMEOUT:" not in out
    assert not list(waitdetach.folder(repo).glob("*")), "the printed result is consumed"
    assert not waitdetach.alive(repo)


def test_a_child_that_ends_within_the_budget_returns_its_code_as_before(repo, child, monkeypatch):
    monkeypatch.setattr(waitdetach, "FRONT_SECONDS", 60.0)
    child.write_text("")
    rc, out = call()
    assert rc == 0 and "merged PR #7" in out and "TIMEOUT:" not in out


def test_an_ended_child_whose_caller_stayed_is_never_printed_again(repo, child):
    """Its caller printed the result already: the same command later is a new run, not the old result (the handover reports it)."""
    child.write_text("")
    assert call()[0] == 0
    (first,) = records(repo)
    child.unlink()
    rc, out = call()
    assert rc == 2 and "TIMEOUT:" in out, out
    assert len(records(repo)) == 2 and first in records(repo)
