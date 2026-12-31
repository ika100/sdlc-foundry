"""Spec 270 acceptance tests: the shared test-worker budget (AC-270.12).

Seams (design.md, Test worker budget): `CPLAT_TEST_WORKER_BUDGET`, `CPLAT_TEST_RUNS_DIR` (the run registry), and in `quiet_limit`
`WAIT_CAP_SECONDS`, `WAIT_POLL_SECONDS`, `pause`. A run registers as the file `<runs dir>/<pid>` holding its workers (`0` while it
waits). Other live runs are stood in for by sleeping processes that own such a file.
"""
import json
import os
import stat
import subprocess
import sys
import threading
import time

import pytest
import waiting

import quiet
import quiet_limit


_PROCS = []


@pytest.fixture()
def runs(tmp_path, monkeypatch):
    d = tmp_path / "runs"
    d.mkdir()
    monkeypatch.setenv("CPLAT_TEST_RUNS_DIR", str(d))
    monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", "12")
    yield d
    for p in _PROCS:
        p.kill()
        p.wait()
    _PROCS.clear()


def other(runs, workers):
    """A live test run of another process that holds `workers`."""
    p = subprocess.Popen([sys.executable, "-c", "import threading; threading.Event().wait(60)"])
    _PROCS.append(p)
    (runs / str(p.pid)).write_text(str(workers))
    return p


# ---------------- AC-270.12: budget and share ----------------

def test_the_budget_is_the_environment_value_else_the_cpu_cores_ac_270_12(monkeypatch):  # AC-270.12
    monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", "7")
    assert quiet_limit.budget() == 7
    for bad in ("0", "-3", "many", "2.5", ""):
        monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", bad)
        assert quiet_limit.budget() == (os.cpu_count() or 1), bad
    monkeypatch.delenv("CPLAT_TEST_WORKER_BUDGET")
    assert quiet_limit.budget() == (os.cpu_count() or 1)


def test_a_run_takes_budget_divided_by_the_running_test_runs_and_at_least_one_ac_270_12(monkeypatch):  # AC-270.12
    monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", "12")
    assert [quiet_limit.share(n) for n in (1, 2, 4, 5, 12, 20)] == [12, 6, 3, 2, 1, 1]


def test_there_is_no_floor_of_four_workers_any_more_ac_270_12(runs):  # AC-270.12
    for _ in range(3):
        other(runs, 3)
    assert quiet_limit.active_runs() == 4
    assert quiet_limit.workers() == 3                              # 12 // 4
    os.environ["CPLAT_TEST_WORKER_BUDGET"] = "4"
    other(runs, 1)
    assert quiet_limit.workers() == 1                              # 4 // 5 -> 1, not the old floor of 4


def test_the_four_unit_host_stays_within_the_budget_ac_270_12(runs):  # AC-270.12
    for _ in range(3):
        other(runs, 3)
    got = quiet_limit.claim_workers()
    try:
        assert got == 3
        taken = sum(int((runs / e.name).read_text()) for e in runs.iterdir())
        assert taken <= quiet_limit.budget()
    finally:
        quiet_limit.unregister_run()


def test_a_run_alone_takes_the_whole_budget_and_records_it_ac_270_12(runs):  # AC-270.12
    got = quiet_limit.claim_workers()
    try:
        assert got == 12
        assert (runs / str(os.getpid())).read_text().strip() == "12"
    finally:
        quiet_limit.unregister_run()
    assert not (runs / str(os.getpid())).exists()


# ---------------- AC-270.12: waiting for a share ----------------

def test_a_run_waits_for_its_share_until_another_run_ends_ac_270_12(runs, monkeypatch, capsys):  # AC-270.12
    a, b = other(runs, 6), other(runs, 6)                           # the budget is taken
    monkeypatch.setattr(quiet_limit, "WAIT_POLL_SECONDS", 0.01, raising=False)
    polls = []

    def pause(seconds):
        polls.append(seconds)
        if len(polls) == 2:
            (runs / str(a.pid)).unlink()                            # one run ends: 2 runs left, share 6, 6 free
        threading.Event().wait(0.01)

    monkeypatch.setattr(quiet_limit, "pause", pause, raising=False)
    try:
        assert quiet_limit.claim_workers() == 6
    finally:
        quiet_limit.unregister_run()
    assert len(polls) >= 2
    out = capsys.readouterr().out
    assert out.count("test workers: waiting for a share (12 of 12 taken by 2 other runs; starting with 1 worker after 10 min at the latest)") == 1


def test_a_run_that_waited_ten_minutes_starts_with_one_worker_ac_270_12(runs, monkeypatch, capsys):  # AC-270.12
    assert quiet_limit.WAIT_CAP_SECONDS == 600
    other(runs, 6), other(runs, 6)
    monkeypatch.setattr(quiet_limit, "WAIT_CAP_SECONDS", 0.3)
    monkeypatch.setattr(quiet_limit, "WAIT_POLL_SECONDS", 0.02)
    monkeypatch.setattr(quiet_limit, "pause", lambda s: threading.Event().wait(0.02))
    began = time.monotonic()
    try:
        assert quiet_limit.claim_workers() == 1
        assert (runs / str(os.getpid())).read_text().strip() == "1"
    finally:
        quiet_limit.unregister_run()
    assert 0.25 <= time.monotonic() - began < 10
    assert "test workers: waited 10 min; starting with 1 worker" in capsys.readouterr().out


# ---------------- AC-270.12: cplat quiet gives each run its share ----------------

@pytest.fixture()
def quiet_world(tmp_path, monkeypatch, runs):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "devbox"
    fake.write_text(waiting.with_prelude('#!/bin/sh\nprintf "%s\\n" "$@" > "$FAKE_DIR/args"\necho "1 passed"\nexit 0\n'))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    work = tmp_path / "myrepo"
    work.mkdir()
    (work / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"test-fast": "x", "quality": "y", "ci": "z"}}}))
    (tmp_path / "fake").mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_DIR", str(tmp_path / "fake"))
    monkeypatch.delenv("CPLAT_WAIT_CHILD", raising=False)
    import runs as run_store
    monkeypatch.setattr(run_store, "current_run", lambda r: "run-1")
    monkeypatch.setattr(run_store, "add_to", lambda rid, name, item, **k: None)
    return tmp_path / "fake"


@pytest.mark.parametrize("script", ["test-fast", "quality", "ci"])
def test_quiet_gives_the_script_its_share_as_test_fast_workers_ac_270_12(runs, quiet_world, script):  # AC-270.12
    for _ in range(3):
        other(runs, 3)
    assert quiet.main([script]) == 0
    args = (quiet_world / "args").read_text().split()
    assert "TEST_FAST_WORKERS=3" in args
    assert not (runs / str(os.getpid())).exists()                    # unregistered when the run ends


def test_an_idle_host_gives_the_run_the_whole_budget_ac_270_12(runs, quiet_world, monkeypatch):  # AC-270.12
    monkeypatch.setenv("CPLAT_TEST_WORKER_BUDGET", "3")           # below the old floor of 4
    assert quiet.main(["test-fast"]) == 0
    assert "TEST_FAST_WORKERS=3" in (quiet_world / "args").read_text().split()


@pytest.mark.parametrize("exit_code", [0, 1], ids=["passing", "failing"])
def test_the_same_run_ends_the_same_idle_or_with_four_units_testing_ac_270_12(runs, quiet_world, capsys, exit_code):  # AC-270.12
    fake = quiet_world.parent / "bin" / "devbox"
    fake.write_text(waiting.with_prelude(f'#!/bin/sh\nprintf "%s\\n" "$@" > "$FAKE_DIR/args"\necho "1 passed"\nexit {exit_code}\n'))
    assert quiet.main(["test-fast"]) == exit_code                     # idle host: the whole budget
    idle_args = (quiet_world / "args").read_text().split()
    idle_out = capsys.readouterr().out
    for _ in range(3):
        other(runs, 3)                                                # three more units testing, with this one four
    assert quiet.main(["test-fast"]) == exit_code
    busy_args = (quiet_world / "args").read_text().split()
    busy_out = capsys.readouterr().out
    assert "TEST_FAST_WORKERS=12" in idle_args and "TEST_FAST_WORKERS=3" in busy_args          # only the share differs
    # the share, and the two file names that hold the second the run began
    differs = ("TEST_FAST_WORKERS=", "PYTEST_PROGRESS_FILE=", "PLATFORM_TEST_LIMITS_FILE=")
    assert [a for a in idle_args if not a.startswith(differs)] == [a for a in busy_args if not a.startswith(differs)]
    assert ("1 passed" in idle_out) == ("1 passed" in busy_out)
    assert "waiting for a share" not in busy_out                      # the budget covered all four: no wait


def test_ci_local_sizes_pytest_by_the_share_ac_270_12():  # AC-270.12
    text = (quiet_limit.Path(__file__).resolve().parents[2] / "scripts" / "ci-local.sh").read_text()
    assert '${TEST_FAST_WORKERS:-auto}' in text


# ---------------- AC-270.12: no "hung" stop while the log grows ----------------

def _running_test(tmp_path, with_end=False):
    progress = tmp_path / "p"
    progress.write_text("start t::slow\n")
    log = tmp_path / "log"
    log.write_text("x\n")
    proc = quiet_limit.start([sys.executable, "-c", "import threading; threading.Event().wait(60)"], cwd=tmp_path,
                             out=subprocess.DEVNULL, env=dict(os.environ))
    return proc, progress, log


def _grow(log, stop):
    while not stop.is_set():
        with log.open("a") as fh:
            fh.write("output\n")
        stop.wait(0.03)


def test_a_test_is_not_hung_while_the_log_still_grows_ac_270_12(tmp_path, monkeypatch):  # AC-270.12
    monkeypatch.setattr(quiet_limit, "POLL_SECONDS", 0.03)
    monkeypatch.setattr(quiet_limit, "HUNG_SECONDS", 0.3)
    proc, progress, log = _running_test(tmp_path)
    stop = threading.Event()
    t = threading.Thread(target=_grow, args=(log, stop))
    t.start()
    try:
        got = quiet_limit.wait_until(proc, time.monotonic() + 1.2, watch=progress, progress=progress, log=log)
        assert got is None                                           # a slow test on a loaded host, not a hung one
        stop.set()
        t.join()
        got = quiet_limit.wait_until(proc, time.monotonic() + 30, watch=progress, progress=progress, log=log)
        assert got == quiet_limit.Hung("t::slow", 0.3)               # the log stopped growing: now it is hung
    finally:
        stop.set()
        t.join()
        quiet_limit.stop(proc)


def test_a_detached_run_is_not_stalled_while_the_log_grows_ac_270_12(tmp_path, monkeypatch):  # AC-270.12
    monkeypatch.setattr(quiet_limit, "POLL_SECONDS", 0.03)
    proc, progress, log = _running_test(tmp_path)
    stop = threading.Event()
    t = threading.Thread(target=_grow, args=(log, stop))
    t.start()
    try:
        assert quiet_limit.wait_until(proc, time.monotonic() + 1.0, stall=0.3, progress=progress, log=log) is None
        stop.set()
        t.join()
        got = quiet_limit.wait_until(proc, time.monotonic() + 30, stall=0.3, progress=progress, log=log)
        assert got == quiet_limit.Stalled(0.3)
    finally:
        stop.set()
        t.join()
        quiet_limit.stop(proc)
