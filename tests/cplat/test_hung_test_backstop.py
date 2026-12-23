"""A hung test can never block a generated repo's run much longer than its limit (journey 40: a test hung 5.5 min past the
120 s limit, then `cplat quiet` waited out its 9 minutes).

Part 1, the template plugin `platform_test_limit`: GRACE_S after the limit the test process prints `hung: <test id>` and every
stack, and exits, even when the test swallows the limit's exception in a teardown or ignores SIGALRM. Nested pytest runs with
LIMIT_S and GRACE_S shortened by a shim plugin loaded first.
Part 2, `cplat quiet test-fast`: a test that started and did not end within `HUNG_SECONDS` stops the run, which is named with its
place in the stacks. A fake `devbox` runs a real nested pytest with the progress plugin and the template plugin.
"""
import json
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

import quiet
import quiet_limit
from waiting import wait_gone, with_prelude

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "templates" / "service-python" / "scripts" / "pytest_limit" / "platform_test_limit.py"
LIMIT, GRACE = 1, 1
XDIST = __import__("importlib").util.find_spec("xdist") is not None

SWALLOWING_TEARDOWN = '''import threading

import pytest

RELEASE = threading.Event()


@pytest.fixture
def portal():
    yield
    while not RELEASE.is_set():      # like a client portal that waits for its thread again after an interrupt
        try:
            RELEASE.wait(60)
        except BaseException:
            continue


def test_ok_before():
    assert True


def test_stuck_teardown(portal):
    assert True
'''

IGNORES_ALARM = '''import signal
import threading


def test_ignores_the_alarm():
    signal.signal(signal.SIGALRM, signal.SIG_IGN)
    threading.Event().wait(60)
'''


def nested(tmp_path, files, *args, limit=LIMIT, grace=GRACE, env_extra=None, timeout=60):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    timeout: a per-test limit of some other tool\n")
    (tmp_path / "short_limit.py").write_text(
        f"import platform_test_limit\nplatform_test_limit.LIMIT_S = {limit}\nplatform_test_limit.GRACE_S = {grace}\n"
        "import sys\nsys.stderr.write(f'shim: {platform_test_limit.__file__}\\n')\n")
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST", "PYTEST_XDIST_WORKER", "PYTEST_TIMEOUT",
                        "PLATFORM_TEST_LIMITS_FILE", "PYTEST_PROGRESS_FILE")}
    env["PYTHONPATH"] = os.pathsep.join([str(PLUGIN.parent), str(tmp_path)])
    env.update(env_extra or {})
    start = time.monotonic()
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "short_limit", "-p", "platform_test_limit",
                            *args], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise AssertionError(f"the nested run did not end in {timeout} s; out: {e.stdout!r} err: {e.stderr!r}") from None
    return p, time.monotonic() - start


def line_of(text, needle):
    return next(i for i, ln in enumerate(text.splitlines(), 1) if needle in ln)


# ---------------- Part 1: the plugin's backstop ----------------

def test_a_teardown_that_swallows_the_limit_is_stopped_and_named(tmp_path):
    p, took = nested(tmp_path, {"test_portal.py": SWALLOWING_TEARDOWN}, "-q")
    err = p.stderr
    assert p.returncode != 0, p.stdout + err
    assert took < LIMIT + GRACE + 20, f"the run took {took:.0f} s"
    assert "hung: test_portal.py::test_stuck_teardown (no end after 2 s" in err, err
    assert f"line {line_of(SWALLOWING_TEARDOWN, 'RELEASE.wait(60)')} in portal" in err, err   # the stuck frame is printed


def test_a_test_that_ignores_sigalrm_is_stopped_and_named(tmp_path):
    p, took = nested(tmp_path, {"test_alarm.py": IGNORES_ALARM}, "-q")
    assert p.returncode != 0 and took < LIMIT + GRACE + 20, (took, p.stdout + p.stderr)
    assert "hung: test_alarm.py::test_ignores_the_alarm (no end after 2 s" in p.stderr, p.stderr
    assert f"line {line_of(IGNORES_ALARM, 'Event().wait(60)')} in test_ignores_the_alarm" in p.stderr, p.stderr


@pytest.mark.skipif(not XDIST, reason="pytest-xdist is not installed here")
def test_under_xdist_the_hung_worker_is_replaced_and_the_run_goes_on(tmp_path):
    files = {"test_alarm.py": IGNORES_ALARM,
             "test_fine.py": "".join(f"def test_fine_{i}():\n    assert True\n\n" for i in range(4))}
    p, took = nested(tmp_path, files, "-q", "-n", "2", "-p", "xdist")
    out = p.stdout + p.stderr
    assert p.returncode == 1 and took < LIMIT + GRACE + 30, (took, out)
    assert "hung: test_alarm.py::test_ignores_the_alarm" in out, out
    assert "4 passed" in p.stdout and "1 failed" in p.stdout, out


def test_a_test_under_the_limit_is_unaffected(tmp_path):
    slow = "import threading\n\n\ndef test_slow():\n    threading.Event().wait(1.0)\n\n\ndef test_quick():\n    assert True\n"
    # a 1 s test well under the limit: the margin is wide because a loaded machine (parallel CI, dispatcher units) slows
    # the nested run, and a bigger limit costs nothing when no test hangs
    p, _ = nested(tmp_path, {"test_slow.py": slow}, "-q", limit=6, grace=2)
    assert p.returncode == 0 and "2 passed" in p.stdout, p.stdout + p.stderr
    assert "hung:" not in p.stderr


def test_a_test_with_its_own_limit_gets_the_backstop_after_it_and_records_it(tmp_path):
    marked = ("import threading\n\nimport pytest\n\n\n@pytest.mark.timeout(10)\ndef test_slow_but_allowed():\n"
              f"    threading.Event().wait({LIMIT + GRACE + 1})\n\n\n@pytest.mark.timeout(0)\ndef test_no_limit():\n    assert True\n")
    limits = tmp_path / "run.limits"
    p, _ = nested(tmp_path, {"test_marked.py": marked}, "-q", env_extra={"PLATFORM_TEST_LIMITS_FILE": str(limits)})
    assert p.returncode == 0 and "2 passed" in p.stdout, p.stdout + p.stderr
    assert limits.is_file(), p.stderr
    records = limits.read_text().splitlines()
    assert records[0] == f"pid {records[0].split()[-1]}" and records[0].split()[-1].isdigit(), records   # the test process
    assert records[1:] == [f"limit {10 + GRACE} test_marked.py::test_slow_but_allowed",
                                               "limit 0 test_marked.py::test_no_limit"]


# ---------------- Part 2: cplat quiet's hung watch ----------------

FAKE_DEVBOX = f"""#!{sys.executable}
import os, sys
args = sys.argv[2:]
env = dict(os.environ)
while args and args[0] == "-e":
    k, _, v = args[1].partition("=")
    env[k] = v
    args = args[2:]
env["PYTHONPATH"] = os.pathsep.join([os.path.join(os.getcwd(), "scripts", "pytest_limit"), os.getcwd(), env.get("PYTHONPATH", "")])
env["PYTEST_ADDOPTS"] = env.get("PYTEST_ADDOPTS", "") + " -p shim_limit -p platform_test_limit"
env.pop("PYTEST_TIMEOUT", None)
os.execve(sys.executable, [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", *args[2:]], env)
"""

HANGS_FOR_GOOD = '''import threading


def test_quick():
    assert True


def test_hangs():
    threading.Event().wait(120)
'''


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "devbox"
    fake.write_text(with_prelude(FAKE_DEVBOX))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    work = tmp_path / "myrepo"
    (work / "scripts" / "pytest_limit").mkdir(parents=True)
    (work / "scripts" / "pytest_limit" / "platform_test_limit.py").write_bytes(PLUGIN.read_bytes())
    (work / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"test-fast": "x"}}}))
    (work / "pytest.ini").write_text("[pytest]\n")
    monkeypatch.chdir(work)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for k in ("PYTEST_ADDOPTS", "PYTEST_TIMEOUT", "PYTEST_CURRENT_TEST", "PYTEST_XDIST_WORKER"):
        monkeypatch.delenv(k, raising=False)
    import runs
    monkeypatch.setattr(runs, "current_run", lambda r: "run-1")
    monkeypatch.setattr(runs, "add_to", lambda rid, name, item, **k: None)
    monkeypatch.setattr(quiet_limit, "load", lambda: 0.0)
    monkeypatch.setattr(quiet_limit, "cpus", lambda: 1)     # 2 workers would need xdist in the nested run; -n is not passed
    monkeypatch.setattr(quiet_limit, "POLL_SECONDS", 0.2)
    monkeypatch.setattr(quiet_limit, "STACKS_WAIT_SECONDS", 1.0)

    def shim(limit, grace):
        (work / "shim_limit.py").write_text(
            f"import platform_test_limit\nplatform_test_limit.LIMIT_S = {limit}\nplatform_test_limit.GRACE_S = {grace}\n")
    return work, shim


def test_quiet_stops_a_hung_test_names_it_and_where_it_hangs(repo, capsys, monkeypatch):
    work, shim = repo
    shim(60, 30)                                       # the plugin's own backstop is far away: quiet's watch acts
    monkeypatch.setattr(quiet_limit, "HUNG_SECONDS", 2)
    (work / "test_h.py").write_text(HANGS_FOR_GOOD)
    start = time.monotonic()
    ignored = signal.signal(signal.SIGUSR2, signal.SIG_IGN)   # inherited as ignored, as from some CI runners: still dumps
    try:
        assert quiet.main(["test-fast"]) == 124
    finally:
        signal.signal(signal.SIGUSR2, ignored)
    took = time.monotonic() - start
    out = capsys.readouterr().out.splitlines()
    assert took < 30, f"quiet took {took:.0f} s"
    assert out[0].startswith("FAILED (hung test, stopped after 2 s): devbox run test-fast (log: "), out
    assert out[1] == f"hung: test_h.py::test_hangs (no end after 2 s) at test_h.py:{line_of(HANGS_FOR_GOOD, 'wait(120)')} in test_hangs", out


def test_quiet_names_a_test_the_plugins_backstop_stopped_and_does_not_rerun_it(repo, capsys, monkeypatch):
    work, shim = repo
    shim(1, 1)
    (work / "test_alarm.py").write_text(IGNORES_ALARM)
    monkeypatch.setattr(quiet, "_flaky", lambda *a: pytest.fail("a hung test was run again alone"))
    assert quiet.main(["test-fast"]) not in (0, 124)
    out = capsys.readouterr().out.splitlines()
    want = (f"hung: test_alarm.py::test_ignores_the_alarm (no end after 2 s) at test_alarm.py:"
            f"{line_of(IGNORES_ALARM, 'Event().wait(60)')} in test_ignores_the_alarm")
    assert want in out, out


def test_a_test_with_a_longer_limit_of_its_own_is_not_stopped_by_the_watch(repo, capsys, monkeypatch):
    work, shim = repo
    shim(60, 1)
    monkeypatch.setattr(quiet_limit, "HUNG_SECONDS", 1)
    monkeypatch.setattr(quiet_limit, "HUNG_MARGIN_SECONDS", 0)
    (work / "test_s.py").write_text("import threading\n\nimport pytest\n\n\n@pytest.mark.timeout(30)\ndef test_slow():\n"
                                    "    threading.Event().wait(3)\n")
    assert quiet.main(["test-fast"]) == 0, capsys.readouterr().out


def test_the_watch_is_off_in_a_repo_without_the_backstop_plugin(tmp_path):
    progress = tmp_path / "x.progress"
    assert quiet_limit.watched(tmp_path, progress) is None
    plugin = tmp_path / quiet_limit.LIMIT_PLUGIN
    plugin.parent.mkdir(parents=True)
    plugin.write_text("LIMIT_S = 120\n")                     # a plugin from before the backstop
    assert quiet_limit.watched(tmp_path, progress) is None
    plugin.write_bytes(PLUGIN.read_bytes())
    assert quiet_limit.watched(tmp_path, progress) == progress


def test_wait_until_reports_the_first_test_past_its_time_and_the_process_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(quiet_limit, "HUNG_SECONDS", 1)
    monkeypatch.setattr(quiet_limit, "POLL_SECONDS", 0.1)
    progress = tmp_path / "run.log.progress"
    progress.write_text("# cplat test progress\nstart t/a.py::done\nend t/a.py::done\nstart t/a.py::stuck\n")
    proc = quiet_limit.start([sys.executable, "-c", "import threading; threading.Event().wait(60)"], cwd=tmp_path,
                             out=subprocess.DEVNULL, env=dict(os.environ))
    try:
        got = quiet_limit.wait_until(proc, time.monotonic() + 30, watch=progress)
    finally:
        quiet_limit.stop(proc)
    assert got == quiet_limit.Hung("t/a.py::stuck", 1)
    wait_gone(proc.pid)


def test_xdist_crash_report_ends_the_test_in_the_progress_file(tmp_path):
    sys.path.insert(0, str(quiet_limit.PLUGIN_DIR))
    try:
        import cplat_test_progress as plugin
    finally:
        sys.path.remove(str(quiet_limit.PLUGIN_DIR))
    progress = tmp_path / "p"
    progress.write_text("")
    old = plugin._path
    plugin._path = str(progress)
    try:
        plugin.pytest_runtest_logstart("t/a.py::x", None)
        plugin.pytest_runtest_logreport(type("R", (), {"when": "???", "nodeid": "t/a.py::x"})())
        plugin.pytest_runtest_logreport(type("R", (), {"when": "call", "nodeid": "t/a.py::y"})())
    finally:
        plugin._path = old
    assert quiet_limit.still_running(progress) == []
