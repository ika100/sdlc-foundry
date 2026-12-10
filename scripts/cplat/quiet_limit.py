"""Spec 185 (AC-185.4, AC-185.5): `cplat quiet test-fast` gives up after 9 minutes, stops the run with every process it
started and names the tests that still run, learned from an injected pytest plugin (`test_progress/`).

A hung test stops the run sooner: in a repo whose `platform_test_limit` plugin has the backstop, one test that started and did
not end within HUNG_SECONDS (its own limit plus 60 s when it sets one) makes quiet print every test process's stacks into the
log, stop the run and name the test with its place in the stacks (`hung: <test id> … at <file>:<line> in <function>`)."""
from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

GIVE_UP_SECONDS = 540             # seam: tests lower it
GIVE_UP_LABEL = "9 min"
MAX_LISTED = 20
STOP_GRACE_SECONDS = 5
PROGRESS_ENV = "PYTEST_PROGRESS_FILE"
PLUGIN_DIR = Path(__file__).resolve().parent / "test_progress"
NOT_REPORTED = "not reported by this test runner"
WORKERS_ENV = "TEST_FAST_WORKERS"
OVERLOAD_PER_CPU = 1.0            # load per CPU from which a slow run is the machine's, not the tests'
HUNG_SECONDS = 180                # seam: the plugin's backstop (120 s limit + 30 s grace) fires first; this is the second line
HUNG_MARGIN_SECONDS = 30          # over a test's own backstop (from the limits file)
POLL_SECONDS = 2.0
STACKS_WAIT_SECONDS = 2.0
LIMITS_ENV = "PLATFORM_TEST_LIMITS_FILE"
LIMIT_PLUGIN = Path("scripts") / "pytest_limit" / "platform_test_limit.py"
STACK_LINE = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+) in (?P<func>\S+)')
HUNG_LINE = re.compile(r"^hung: (?P<node>.+?) \(no end after (?P<secs>[\d.]+) s")


@dataclass
class Hung:
    """A test that started and did not end within its time: what `wait_until` returns instead of an exit code."""
    nodeid: str
    seconds: float


def cpus() -> int:   # seam: tests replace this
    return os.cpu_count() or 1


def load() -> float:   # seam: tests replace this
    try:
        return os.getloadavg()[0]
    except (OSError, AttributeError):
        return 0.0


def workers() -> int:
    """pytest-xdist workers sized by the machine (#1119): the CPUs the current load leaves free, at least 2, at most all CPUs."""
    n = cpus()
    return max(2, min(n, round(n - load())))


def overloaded() -> float | None:
    """The load when it reaches `OVERLOAD_PER_CPU` per CPU, else None."""
    v = load()
    return v if v >= OVERLOAD_PER_CPU * cpus() else None


def progress_env(log: Path) -> tuple[dict[str, str], Path]:
    """Environment additions that load the progress plugin into a pytest run, and the progress file it writes."""
    progress = Path(f"{log}.progress")
    old_path = os.environ.get("PYTHONPATH", "")
    old_opts = os.environ.get("PYTEST_ADDOPTS", "")
    return {
        "PYTHONPATH": f"{PLUGIN_DIR}{os.pathsep}{old_path}" if old_path else str(PLUGIN_DIR),
        "PYTEST_ADDOPTS": f"{old_opts} -p cplat_test_progress".strip(),
        PROGRESS_ENV: str(progress),
        LIMITS_ENV: str(limits_path(progress)),
        WORKERS_ENV: str(workers()),
    }, progress


def limits_path(progress: Path) -> Path:
    return progress.with_name(progress.name.removesuffix(".progress") + ".limits")


def watched(cwd: Path, progress: Path) -> Path | None:
    """`progress` when the repo's per-test limit plugin has the backstop (and writes the limits file), else None: without it
    a test with a longer limit of its own would be stopped by the hung watch."""
    try:
        return progress if LIMITS_ENV in (cwd / LIMIT_PLUGIN).read_text(errors="replace") else None
    except OSError:
        return None


def with_env(cmd: list[str], add: dict[str, str]) -> list[str]:
    """`devbox run <script> …` as `devbox run -e KEY=VALUE … <script> …`: devbox resets PYTHONPATH in its own environment."""
    return cmd[:2] + [a for k, v in add.items() for a in ("-e", f"{k}={v}")] + cmd[2:]


def start(cmd: list[str], *, cwd: Path, out, env: dict[str, str]) -> subprocess.Popen:
    """Start `cmd` in its own session, so `stop` reaches every process it starts."""
    return subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=True)


def wait_until(proc: subprocess.Popen, deadline: float, watch: Path | None = None) -> int | Hung | None:
    """Exit code of `proc`, None when the monotonic `deadline` passes first, or a `Hung` when `watch` (a progress file) shows a
    test that started and did not end within its time."""
    if watch is None:
        try:
            return proc.wait(timeout=max(deadline - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            return None
    seen: dict[str, float] = {}
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            return proc.wait(timeout=min(left, POLL_SECONDS))
        except subprocess.TimeoutExpired:
            pass
        hung = _hung(watch, seen, time.monotonic())
        if hung is not None:
            return hung


def _limits(progress: Path) -> dict[str, float]:
    """{test id: its backstop in seconds (0: none)} from the limits file the plugin writes."""
    try:
        text = limits_path(progress).read_text(errors="replace")
    except OSError:
        return {}
    got: dict[str, float] = {}
    for ln in text.splitlines():
        kind, _, rest = ln.partition(" ")
        secs, _, node = rest.partition(" ")
        if kind == "limit" and node:
            try:
                got[node] = float(secs)
            except ValueError:
                continue
    return got


def _hung(progress: Path, seen: dict[str, float], now: float) -> Hung | None:
    """The first running test past its time; `seen` keeps when each running test was first seen."""
    running = still_running(progress) or []
    for gone in set(seen) - set(running):
        del seen[gone]
    for node in running:
        seen.setdefault(node, now)
    limits = _limits(progress) if running else {}
    for node in running:
        own = limits.get(node)
        if own == 0:
            continue
        after = HUNG_SECONDS if own is None else max(HUNG_SECONDS, own + HUNG_MARGIN_SECONDS)
        if now - seen[node] >= after:
            return Hung(node, after)
    return None


def _group_pythons(pgid: int) -> list[int]:
    """Python processes of the process group (the test processes), from `ps`."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for ln in out.splitlines():
        parts = ln.split(None, 2)
        if len(parts) == 3 and parts[1] == str(pgid) and re.search(r"python|pytest", parts[2]) and int(parts[0]) != os.getpid():
            pids.append(int(parts[0]))
    return pids


def dump_stacks(proc: subprocess.Popen, log: Path) -> int:
    """Make every test process of the run print its stacks into `log` (the plugin registers SIGUSR2), then give them a moment.
    Returns the log's size before, where the stacks start."""
    try:
        offset = log.stat().st_size
    except OSError:
        offset = 0
    sig = getattr(signal, "SIGUSR2", None)
    if sig is None:
        return offset
    for pid in _group_pythons(proc.pid):
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
    try:
        proc.wait(timeout=STACKS_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        pass
    return offset


def _where(lines: list[str], nodeid: str) -> str:
    """` at <file>:<line> in <function>`: the innermost frame in the test's file of the first stack dump in `lines`, else ''."""
    test_file = nodeid.split("::", 1)[0]
    for ln in lines:
        m = STACK_LINE.match(ln)
        if m and (m["file"] == test_file or m["file"].endswith("/" + test_file)):
            return f" at {test_file}:{m['line']} in {m['func']}"
    return ""


def hung_lines(log: Path, hung: Hung, offset: int = 0) -> list[str]:
    """What quiet prints for a run it stopped because of `hung`; the stacks start at byte `offset` of the log."""
    try:
        with log.open("rb") as fh:
            fh.seek(offset)
            lines = fh.read().decode(errors="replace").splitlines()
    except OSError:
        lines = []
    where = _where(lines, hung.nodeid) or " (no stack in the log)"
    return [f"FAILED (hung test, stopped after {hung.seconds:g} s): devbox run test-fast (log: {log})",
            f"hung: {hung.nodeid} (no end after {hung.seconds:g} s){where}"]


def hung_in_log(text: str) -> list[str]:
    """`hung: …` lines the plugin's backstop printed into a run's log, each with the test's place in the stacks after it."""
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        m = HUNG_LINE.match(ln)
        if m:
            out.append(f"hung: {m['node']} (no end after {m['secs']} s){_where(lines[i + 1:], m['node'])}")
    return out


def _killpg(proc: subprocess.Popen, sig: int) -> None:
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def stop(proc: subprocess.Popen) -> None:
    """SIGTERM the process group, SIGKILL it after the grace period, and reap."""
    _killpg(proc, signal.SIGTERM)
    try:
        proc.wait(timeout=STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        pass
    _killpg(proc, signal.SIGKILL)   # also members that outlived the leader
    proc.wait()


def still_running(progress: Path) -> list[str] | None:
    """Tests started and not ended, in start order; None when the file does not exist (not pytest)."""
    try:
        text = progress.read_text(errors="replace")
    except OSError:
        return None
    running: dict[str, None] = {}
    for ln in text.splitlines():
        kind, _, node = ln.partition(" ")
        if kind == "start" and node:
            running[node] = None
        elif kind == "end":
            running.pop(node, None)
    return list(running)


def gave_up_lines(script: str, log: Path, progress: Path) -> list[str]:
    lines = [f"FAILED (gave up after {GIVE_UP_LABEL}): devbox run {script} (log: {log})"]
    busy = overloaded()
    if busy is not None:
        lines.append(f"environment: machine overloaded (load {busy:.0f}); the run was slow, not failing")
    tests = still_running(progress)
    if tests is None:
        return lines + [f"still running: {NOT_REPORTED}"]
    if not tests:
        return lines + ["still running: no test (every test ended; the run blocks after the last one)"]
    lines += [f"still running: {t}" for t in tests[:MAX_LISTED]]
    if len(tests) > MAX_LISTED:
        lines.append(f"... and {len(tests) - MAX_LISTED} more")
    return lines
