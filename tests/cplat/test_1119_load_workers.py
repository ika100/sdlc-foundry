"""#1119: test-fast sizes pytest workers by the machine load, and a give-up under high load names the machine."""
import os
import subprocess
import sys
import time

import core
import quiet_limit
from waiting import with_prelude


def fake(monkeypatch, cpus, load):
    monkeypatch.setattr(quiet_limit, "cpus", lambda: cpus)
    monkeypatch.setattr(quiet_limit, "load", lambda: load)


def test_workers_follow_the_active_runs_not_the_load(monkeypatch):
    """#1633: CPUs divided by the live test-fast runs (this one included), at least 4, at most all CPUs."""
    fake(monkeypatch, 16, 118.0)                     # a loaded machine alone: all CPUs
    assert quiet_limit.workers() == 16
    runs = quiet_limit.runs_dir()
    runs.mkdir(parents=True, exist_ok=True)
    others = [subprocess.Popen([sys.executable, "-c", "import threading; threading.Event().wait(60)"]) for _ in range(2)]
    try:
        for p in others:
            (runs / str(p.pid)).write_text("")
        assert quiet_limit.active_runs() == 3
        assert quiet_limit.workers() == 5            # 16 // 3
        fake(monkeypatch, 8, 0.0)
        assert quiet_limit.workers() == 2            # 8 // 3: no floor of 4 any more (AC-270.12)
        fake(monkeypatch, 2, 0.0)
        assert quiet_limit.workers() == 1            # at least 1
    finally:
        for p in others:
            p.kill()
            p.wait()


def test_a_detached_run_is_cut_off_only_when_no_test_ends(monkeypatch, tmp_path):
    """#1633: CPLAT_WAIT_CHILD: stall cap from the progress file's end records, a safety ceiling, foreground cap unchanged."""
    assert quiet_limit.stall_seconds() is None and quiet_limit.give_up_seconds() == quiet_limit.GIVE_UP_SECONDS
    monkeypatch.setenv("CPLAT_WAIT_CHILD", "abc")
    assert quiet_limit.stall_seconds() == quiet_limit.STALL_SECONDS
    assert quiet_limit.give_up_seconds() == quiet_limit.DETACHED_CEILING_SECONDS
    monkeypatch.setattr(quiet_limit, "POLL_SECONDS", 0.05)
    progress = tmp_path / "p"
    progress.write_text("# x\n")
    proc = quiet_limit.start([sys.executable, "-c", "import threading; threading.Event().wait(60)"], cwd=tmp_path,
                             out=subprocess.DEVNULL, env=dict(os.environ))
    try:
        # a test ends every 0.1 s: a stall of 0.5 s never fires before the deadline
        import threading
        stop = threading.Event()

        def writer():
            i = 0
            while not stop.is_set():
                with progress.open("a") as fh:
                    fh.write(f"start t::{i}\nend t::{i}\n")
                i += 1
                stop.wait(0.05)
        t = threading.Thread(target=writer)
        t.start()
        try:
            assert quiet_limit.wait_until(proc, time.monotonic() + 0.8, stall=0.4, progress=progress) is None
        finally:
            stop.set()
            t.join()
        got = quiet_limit.wait_until(proc, time.monotonic() + 30, stall=0.4, progress=progress)
        assert got == quiet_limit.Stalled(0.4)
    finally:
        quiet_limit.stop(proc)


def test_the_platform_repo_has_the_hung_test_watch(tmp_path):
    progress = tmp_path / "x.progress"
    assert quiet_limit.watched(core.PLATFORM_ROOT, progress) == progress
    env, _ = quiet_limit.progress_env(tmp_path / "x", core.PLATFORM_ROOT)
    assert "-p platform_test_limit" in env["PYTEST_ADDOPTS"] and "pytest_limit" in env["PYTHONPATH"]


def test_give_up_names_workers_and_tests_per_minute(tmp_path):
    progress = tmp_path / "p"
    progress.write_text("start t::a\nend t::a\nstart t::b\nend t::b\nstart t::c\n")
    lines = quiet_limit.gave_up_lines("test-fast", tmp_path / "log", progress, workers_n=4, elapsed=60.0)
    assert lines[0].startswith("FAILED (gave up after ")
    assert lines[1] == "run: 4 workers, 2 tests ended in 1 min (2.0 tests/min)"
    assert "still running: t::c" in lines
    stalled = quiet_limit.gave_up_lines("test-fast", tmp_path / "log", progress, stalled=quiet_limit.Stalled(600))
    assert stalled[0].startswith("FAILED (gave up: no test ended for 10 min)")


def test_dead_runs_are_pruned_and_registered_ones_removed(monkeypatch):
    runs = quiet_limit.runs_dir()
    runs.mkdir(parents=True, exist_ok=True)
    (runs / "2147483646").write_text("")             # no such process
    quiet_limit.register_run()
    assert (runs / str(os.getpid())).exists()
    assert quiet_limit.active_runs() == 1
    assert not (runs / "2147483646").exists()
    quiet_limit.unregister_run()
    assert not (runs / str(os.getpid())).exists()


def test_progress_env_carries_workers(monkeypatch, tmp_path):
    fake(monkeypatch, 8, 4.0)
    env, _ = quiet_limit.progress_env(tmp_path / "log")
    assert env[quiet_limit.WORKERS_ENV] == "8"


def test_give_up_under_load_names_the_machine(monkeypatch, tmp_path):
    fake(monkeypatch, 16, 275.0)
    lines = quiet_limit.gave_up_lines("test-fast", tmp_path / "log", tmp_path / "none")
    assert "environment: machine overloaded (load 275)" in "\n".join(lines)


def test_give_up_on_idle_machine_stays_plain(monkeypatch, tmp_path):
    fake(monkeypatch, 16, 3.0)
    lines = quiet_limit.gave_up_lines("test-fast", tmp_path / "log", tmp_path / "none")
    assert not any("overloaded" in ln for ln in lines)


def _run_test_fast(tmp_path, env_workers, *args):
    """Run devbox.json's real `test-fast` script with fake `uv` and `python3` on PATH; return the argv the fake uv got."""
    import json, os, subprocess
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "uv").write_text(with_prelude(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path}/uv-args"\n'))
    (bin_ / "python3").write_text(with_prelude("#!/bin/sh\nexit 0\n"))      # testselect prints no selection
    for f in ("uv", "python3"):
        (bin_ / f).chmod(0o755)
    script = json.loads((core.PLATFORM_ROOT / "devbox.json").read_text())["shell"]["scripts"]["test-fast"]
    env = {k: v for k, v in os.environ.items() if k != quiet_limit.WORKERS_ENV}
    env["PATH"] = f"{bin_}{os.pathsep}{env['PATH']}"
    env["CI"] = "1"                                         # CI: no share of the host's workers is claimed (#1954)
    if env_workers is not None:
        env[quiet_limit.WORKERS_ENV] = env_workers
    subprocess.run(["bash", "-c", script, "test-fast", *args], cwd=core.PLATFORM_ROOT, env=env, check=True)
    return (tmp_path / "uv-args").read_text().split("\n")


def test_plain_test_fast_uses_the_workers_cplat_quiet_passes(tmp_path):
    argv = _run_test_fast(tmp_path, "3")
    assert argv[argv.index("-n") + 1] == "3"


def test_plain_test_fast_without_the_variable_keeps_auto(tmp_path):
    argv = _run_test_fast(tmp_path, None)
    assert argv[argv.index("-n") + 1] == "auto"


def test_the_workers_variable_is_not_an_outer_cplat_variable():
    assert not quiet_limit.WORKERS_ENV.startswith("CPLAT_")   # AC-178.8 keeps the outer run's CPLAT_* away from the test command
