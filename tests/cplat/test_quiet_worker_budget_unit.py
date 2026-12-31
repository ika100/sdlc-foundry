"""Unit tests of the shared test worker budget (spec 270, AC-270.12): no real sleep, no real devbox."""
import json
import os
import subprocess
import sys

import pytest

import quiet
import quiet_limit

_PROCS: list = []


@pytest.fixture()
def runs(tmp_path, monkeypatch):
    d = tmp_path / "runs"
    d.mkdir()
    monkeypatch.setenv("CPLAT_TEST_RUNS_DIR", str(d))
    monkeypatch.delenv("CPLAT_TEST_WORKER_BUDGET", raising=False)
    monkeypatch.setattr(quiet_limit, "cpus", lambda: 12)
    yield d
    for p in _PROCS:
        p.kill()
        p.wait()
    _PROCS.clear()
    quiet_limit.unregister_run()


def other(runs, text):
    p = subprocess.Popen([sys.executable, "-c", "import threading; threading.Event().wait(60)"])
    _PROCS.append(p)
    (runs / str(p.pid)).write_text(text)
    return p


def test_a_run_alone_takes_the_budget(runs):
    assert quiet_limit.claim_workers() == 12


def test_three_live_entries_holding_zero_split_the_budget_by_four_runs(runs):
    for _ in range(3):
        other(runs, "0")
    assert quiet_limit.claim_workers() == 3


def test_a_small_budget_gives_one_worker(runs, monkeypatch):
    monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", "2")
    assert [quiet_limit.share(n) for n in (1, 2, 4)] == [2, 1, 1]
    for _ in range(3):
        other(runs, "0")
    assert quiet_limit.claim_workers() == 1


def test_the_environment_budget_is_used_and_a_bad_value_ignored(runs, monkeypatch):
    monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", "5")
    assert quiet_limit.budget() == 5
    for bad in ("0", "x", "-1", "1.5"):
        monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", bad)
        assert quiet_limit.budget() == 12


def test_a_run_waits_takes_its_share_when_one_ends_and_prints_one_line(runs, monkeypatch, capsys):
    a, b = other(runs, "6"), other(runs, "6")
    polls = []

    def pause(seconds):
        polls.append(seconds)
        if len(polls) == 3:
            (runs / str(a.pid)).unlink()

    monkeypatch.setattr(quiet_limit, "pause", pause)
    assert quiet_limit.claim_workers() == 6
    assert len(polls) == 3
    assert capsys.readouterr().out.count("test workers: waiting for a share (12 of 12 taken by 2 other runs;") == 1


def test_a_run_takes_one_worker_after_the_cap(runs, monkeypatch, capsys):
    other(runs, "6"), other(runs, "6")
    clock = iter(range(0, 10000, 100))
    monkeypatch.setattr(quiet_limit.time, "monotonic", lambda: float(next(clock)))
    monkeypatch.setattr(quiet_limit, "pause", lambda s: None)
    assert quiet_limit.claim_workers() == 1
    out = capsys.readouterr().out
    assert "waiting for a share" in out and "test workers: waited 10 min; starting with 1 worker" in out
    assert (runs / str(os.getpid())).read_text() == "1"


def test_an_empty_entry_counts_as_a_share(runs):
    other(runs, "")                                  # two runs: share 6; the empty entry counts as 6, so 6 are free
    assert quiet_limit.claim_workers() == 6
    other(runs, "")                                  # three runs: share 4; two empty entries count 4 each, 4 are free
    assert quiet_limit.claim_workers() == 4


def test_a_dead_pid_is_removed(runs):
    (runs / "2147483646").write_text("12")
    assert quiet_limit.claim_workers() == 12
    assert not (runs / "2147483646").exists()


@pytest.mark.parametrize("script", ["quality", "ci"])
def test_quality_and_ci_pass_the_share_and_unregister(runs, tmp_path, monkeypatch, script):
    work = tmp_path / "w"
    work.mkdir()
    (work / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"quality": "x", "ci": "y"}}}))
    monkeypatch.chdir(work)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    seen = []

    real_run = subprocess.run

    def fake_run(cmd, **kw):
        if cmd[0] != "devbox":
            return real_run(cmd, **kw)
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    def fake_start(cmd, **kw):   # `ci` starts its own process through quiet_limit.start
        seen.append(cmd)
        return subprocess.Popen([sys.executable, "-c", "pass"])

    monkeypatch.setattr(quiet.subprocess, "run", fake_run)
    monkeypatch.setattr(quiet_limit, "start", fake_start)
    for _ in range(2):
        other(runs, "0")
    assert quiet.main([script]) == 0
    assert seen[0][:2] == ["devbox", "run"] and seen[0][-1] == script and "TEST_FAST_WORKERS=4" in seen[0]
    assert not (runs / str(os.getpid())).exists()
