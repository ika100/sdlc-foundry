"""Spec 185 (AC-185.4, AC-185.5): `cplat quiet test-fast` gives up after 9 minutes, stops the run with every process it
started and names the tests that still run, learned from an injected pytest plugin (`test_progress/`).

A hung test stops the run sooner: in a repo whose `platform_test_limit` plugin has the backstop, one test that started and did
not end within HUNG_SECONDS (its own limit plus 60 s when it sets one) makes quiet print every test process's stacks into the
log, stop the run and name the test with its place in the stacks (`hung: <test id> … at <file>:<line> in <function>`).
A run whose log or progress file still grows is neither hung nor stalled: a slow test on a loaded host is not a blocked one (AC-270.12)."""
from __future__ import annotations

import atexit
import contextlib
import os
import re
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import gitlock

GIVE_UP_SECONDS = 540             # seam: tests lower it
GIVE_UP_LABEL = "9 min"
GIVE_UP_ENV = "CPLAT_QUIET_GIVE_UP_SECONDS"   # a longer cap (at most GIVE_UP_MAX_SECONDS) for a machine that runs several builds
GIVE_UP_MAX_SECONDS = 3600
DETACHED_CEILING_SECONDS = 3 * 3600   # seam: a detached run (CPLAT_WAIT_CHILD) is stopped at this age even when it progresses (#1633)
STALL_SECONDS = 600               # seam: a detached run is stopped when no test ended for this long
RUNS_DIR_ENV = "CPLAT_TEST_RUNS_DIR"
MAX_LISTED = 20
STOP_GRACE_SECONDS = 5
PROGRESS_ENV = "PYTEST_PROGRESS_FILE"
PLUGIN_DIR = Path(__file__).resolve().parent / "test_progress"
NOT_REPORTED = "not reported by this test runner"
WORKERS_ENV = "TEST_FAST_WORKERS"
BUDGET_ENV = "CPLAT_TEST_WORKER_BUDGET"   # an integer >= 1; anything else is ignored (AC-270.12)
WAIT_CAP_SECONDS = 600                    # seam: tests lower it
WAIT_POLL_SECONDS = 5.0                   # seam
SHARED_SCRIPTS = ("test-fast", "quality", "ci")   # the scripts that take a share of the host's test workers
OVERLOAD_PER_CPU = 1.0            # load per CPU from which a slow run is the machine's, not the tests'
HUNG_SECONDS = 180                # seam: the plugin's backstop (120 s limit + 30 s grace) fires first; this is the second line
HUNG_MARGIN_SECONDS = 30          # over a test's own backstop (from the limits file)
POLL_SECONDS = 2.0
STACKS_WAIT_SECONDS = 2.0
LIMITS_ENV = "PLATFORM_TEST_LIMITS_FILE"
LIMIT_PLUGIN = Path("scripts") / "pytest_limit" / "platform_test_limit.py"
STACK_LINE = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+) in (?P<func>\S+)')
HUNG_LINE = re.compile(r"^hung: (?P<node>.+?) \(no end after (?P<secs>[\d.]+) s")


def give_up_seconds() -> float:
    """The cap of one run: GIVE_UP_SECONDS, or the longer one `$CPLAT_QUIET_GIVE_UP_SECONDS` names (never shorter, at most 1 h).
    A run detached under `cplat headless` (#1414) is not held by one foreground command: it is cut off when no test ends for
    `stall_seconds()`, and only at the safety ceiling while it progresses (#1633)."""
    if os.environ.get("CPLAT_WAIT_CHILD"):
        return float(DETACHED_CEILING_SECONDS)
    try:
        asked = float(os.environ.get(GIVE_UP_ENV) or 0)
    except ValueError:
        asked = 0.0
    return max(float(GIVE_UP_SECONDS), min(asked, float(GIVE_UP_MAX_SECONDS)))


def give_up_label() -> str:
    secs = give_up_seconds()
    return GIVE_UP_LABEL if secs == GIVE_UP_SECONDS else f"{round(secs / 60)} min"


def stall_seconds() -> float | None:
    """How long a detached run may go without a test ending; None for a foreground run (its cap is the 9-minute one)."""
    return float(STALL_SECONDS) if os.environ.get("CPLAT_WAIT_CHILD") else None


@dataclass
class Stalled:
    """What `wait_until` returns for a run in which no test ended for `seconds`."""
    seconds: float


@dataclass
class Hung:
    """A test that started and did not end within its time: what `wait_until` returns instead of an exit code."""
    nodeid: str
    seconds: float


pause = time.sleep   # seam: tests replace this


def cpus() -> int:   # seam: tests replace this
    return os.cpu_count() or 1


def load() -> float:   # seam: tests replace this
    try:
        return os.getloadavg()[0]
    except (OSError, AttributeError):
        return 0.0


def runs_dir() -> Path:   # seam: tests point CPLAT_TEST_RUNS_DIR at a temp dir
    asked = os.environ.get(RUNS_DIR_ENV)
    if asked:
        return Path(asked)
    base = Path("/tmp") if Path("/tmp").is_dir() else Path(tempfile.gettempdir())
    return base / f"cplat-test-fast-runs-{os.getuid() if hasattr(os, 'getuid') else 0}"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _write_entry(text: str) -> bool:
    d = runs_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / str(os.getpid())).write_text(text)
    except OSError:
        return False
    return True


def register_run() -> None:
    """Record this process as a live test run (a file named by its pid); removed by `unregister_run` or at exit."""
    if _write_entry(""):
        atexit.register(unregister_run)


def unregister_run() -> None:
    try:
        (runs_dir() / str(os.getpid())).unlink()
    except OSError:
        pass


def _live() -> dict[int, str]:
    """{pid: entry text} of the live runs other than this one; entries of dead processes are removed."""
    live: dict[int, str] = {}
    try:
        entries = list(runs_dir().iterdir())
    except OSError:
        return live
    for f in entries:
        if not f.name.isdigit() or int(f.name) == os.getpid():
            continue
        if _alive(int(f.name)):
            try:
                live[int(f.name)] = f.read_text().strip()
            except OSError:
                live[int(f.name)] = ""
        else:
            try:
                f.unlink()
            except OSError:
                pass
    return live


def active_runs() -> int:
    """The test runs alive now, this one included; entries of dead processes are removed."""
    return len(_live()) + 1


def budget() -> int:
    """The pytest workers all test runs of the machine share: `$CPLAT_TEST_WORKER_BUDGET` (an integer >= 1), else the CPUs."""
    raw = os.environ.get(BUDGET_ENV, "")
    if raw.isascii() and raw.isdigit() and int(raw) >= 1:
        return int(raw)
    return cpus()


def share(runs: int) -> int:
    return max(1, budget() // max(runs, 1))


def workers() -> int:
    """What a run would take now (AC-270.12, #1633): the budget divided by the live runs, this one included, at least 1."""
    return share(active_runs())


def _taken(others: dict[int, str]) -> int:
    """Workers the other live runs hold; an empty or unreadable entry counts as a share of the live runs."""
    return sum(int(t) if t.isdigit() else share(len(others) + 1) for t in others.values())


def claim_workers() -> int:
    """Register this run, wait until its share of the budget is free (at most WAIT_CAP_SECONDS), record it and return it."""
    if _write_entry("0"):
        atexit.register(unregister_run)
    started = time.monotonic()
    announced = False
    while True:
        others = _live()
        want = share(len(others) + 1)
        taken = _taken(others)
        if budget() - taken >= want:
            _write_entry(str(want))
            return want
        if time.monotonic() - started >= WAIT_CAP_SECONDS:
            _write_entry("1")
            print("test workers: waited 10 min; starting with 1 worker", flush=True)
            return 1
        if not announced:
            announced = True
            print(f"test workers: waiting for a share ({taken} of {budget()} taken by {len(others)} other runs; "
                  "starting with 1 worker after 10 min at the latest)", flush=True)
        pause(WAIT_POLL_SECONDS)


def overloaded() -> float | None:
    """The load when it reaches `OVERLOAD_PER_CPU` per CPU, else None."""
    v = load()
    return v if v >= OVERLOAD_PER_CPU * cpus() else None


def progress_env(log: Path, cwd: Path | None = None, workers_n: int | None = None) -> tuple[dict[str, str], Path]:
    """Environment additions that load the progress plugin into a pytest run, and the progress file it writes.
    `workers_n` is the count the run claimed (callers that claim none get what `workers()` says now).
    A repo that carries the per-test limit plugin with the backstop gets it loaded too, so a hung test is named (#1633)."""
    progress = Path(f"{log}.progress")
    old_path = os.environ.get("PYTHONPATH", "")
    old_opts = os.environ.get("PYTEST_ADDOPTS", "")
    dirs, opts = [str(PLUGIN_DIR)], "-p cplat_test_progress"
    if cwd is not None and watched(cwd, progress) is not None and "platform_test_limit" not in old_opts:
        dirs.append(str((cwd / LIMIT_PLUGIN).parent))
        opts += " -p platform_test_limit"
    return {
        "PYTHONPATH": os.pathsep.join(dirs + ([old_path] if old_path else [])),
        "PYTEST_ADDOPTS": f"{old_opts} {opts}".strip(),
        PROGRESS_ENV: str(progress),
        LIMITS_ENV: str(limits_path(progress)),
        WORKERS_ENV: str(workers() if workers_n is None else workers_n),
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
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    proc.cplat_cwd = cwd  # type: ignore[attr-defined]  # `stop` clears the git lock a killed child leaves in this worktree (#1605)
    return proc


def _size(path: Path | None) -> int:
    try:
        return -1 if path is None else path.stat().st_size
    except OSError:
        return -1


def _ended(progress: Path) -> int:
    try:
        return sum(1 for ln in progress.read_text(errors="replace").splitlines() if ln.startswith("end "))
    except OSError:
        return 0


FULL_RUNS = "test-fast.full-runs"       # #1898: one line `<seconds> <tests ended>` per ended full run, next to the logs


def record_full_run(log: Path, elapsed: float, progress: Path) -> None:
    """Remember how long a full run (no test arguments) took; never raises."""
    with contextlib.suppress(OSError):
        with (log.parent / FULL_RUNS).open("a") as fh:
            fh.write(f"{elapsed:.0f} {_ended(progress)}\n")


def last_full_run(folder: Path) -> tuple[int, int] | None:
    """(seconds, tests ended) of the last recorded full run in `folder`, else None."""
    try:
        parts = (folder / FULL_RUNS).read_text().split()[-2:]
        return int(parts[0]), int(parts[1])
    except (OSError, ValueError, IndexError):
        return None


def progress_note(folder: Path, now: float | None = None) -> str:
    """What the wait message adds for a running `test-fast`: tests ended so far, when the last one ended, how long the last
    full run took and that cplat itself stops a hung run, so a run that is alive is not hung (#1898)."""
    now = time.time() if now is None else now
    try:
        files = sorted(folder.glob("*-test-fast.log.progress"), key=lambda p: p.stat().st_mtime)
    except OSError:
        files = []
    parts = []
    if files:
        ago = max(now - files[-1].stat().st_mtime, 0)
        when = f"{ago / 60:.0f} min" if ago >= 60 else f"{ago:.0f} s"
        parts.append(f"{_ended(files[-1])} tests ended, the last {when} ago")
    last = last_full_run(folder)
    if last is not None and files and Path(f"{str(files[-1]).removesuffix('.progress')}.full").exists():   # never against a few files
        parts.append(f"the last full run ({last[1]} tests) took {last[0] / 60:.0f} min")
    parts.append(f"cplat stops a hung run itself (one test without an end for {HUNG_SECONDS // 60} min, or no test ended for "
                 f"{STALL_SECONDS // 60} min): a run that still progresses is not hung, do not escalate it")
    return "; ".join(parts)


def wait_until(proc: subprocess.Popen, deadline: float, watch: Path | None = None, *, stall: float | None = None,
               progress: Path | None = None, log: Path | None = None) -> int | Hung | Stalled | None:
    """Exit code of `proc`, None when the monotonic `deadline` passes first, a `Hung` when `watch` (a progress file) shows a
    test that started and did not end within its time, or a `Stalled` when `stall` seconds pass with no test ending in
    `progress` (counted from the start of the wait or the last growth of `log` or `progress`, whichever is later); a test
    past its time is hung only when neither file grew for that time either."""
    if watch is None and stall is None:
        try:
            return proc.wait(timeout=max(deadline - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            return None
    seen: dict[str, float] = {}
    ended, last_end, size = 0, time.monotonic(), -1
    grew_at, sizes = last_end, (_size(log), _size(progress))
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        try:
            return proc.wait(timeout=min(left, POLL_SECONDS))
        except subprocess.TimeoutExpired:
            pass
        now = time.monotonic()
        current = (_size(log), _size(progress))
        if current != sizes:
            sizes, grew_at = current, now
        if watch is not None:
            hung = _hung(watch, seen, now, grew_at)
            if hung is not None:
                return hung
        if stall is not None and progress is not None:
            try:
                grown = progress.stat().st_size
            except OSError:
                grown = -1
            if grown != size:
                size = grown
                count = _ended(progress)
                if count != ended:
                    ended, last_end = count, now
            if now - max(last_end, grew_at) >= stall:
                return Stalled(stall)


def _limits(progress: Path) -> dict[str, float]:
    """{test id: its backstop in seconds (0: none)} from the limits file the plugin writes."""
    got: dict[str, float] = {}
    for kind, rest in _limit_records(progress):
        secs, _, node = rest.partition(" ")
        if kind == "limit" and node:
            try:
                got[node] = float(secs)
            except ValueError:
                continue
    return got


def _limit_records(progress: Path) -> list[tuple[str, str]]:
    try:
        text = limits_path(progress).read_text(errors="replace")
    except OSError:
        return []
    return [(kind, rest) for kind, _, rest in (ln.partition(" ") for ln in text.splitlines())]


def stack_pids(progress: Path) -> list[int]:
    """The test processes (`pid <pid>` records) the plugin wrote: each prints its stacks on SIGUSR2."""
    return [int(rest) for kind, rest in _limit_records(progress) if kind == "pid" and rest.strip().isdigit()]


def _hung(progress: Path, seen: dict[str, float], now: float, grew_at: float = float("-inf")) -> Hung | None:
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
        if now - seen[node] >= after and now - grew_at >= after:
            return Hung(node, after)
    return None


def dump_stacks(proc: subprocess.Popen, log: Path, progress: Path) -> int:
    """Make every test process of the run print its stacks into `log` (the plugin registers SIGUSR2 and records its pid),
    then give them a moment. Returns the log's size before, where the stacks start."""
    try:
        offset = log.stat().st_size
    except OSError:
        offset = 0
    sig = getattr(signal, "SIGUSR2", None)
    if sig is None:
        return offset
    for pid in stack_pids(progress):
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
    cwd = getattr(proc, "cplat_cwd", None)
    if cwd is not None:                # a git child killed mid-write leaves an empty index.lock (#1605)
        gitlock.clear(cwd, "command killed")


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


def rate_line(progress: Path, workers_n: int, elapsed: float) -> str:
    """How fast the run went, so slow is not read as hung: workers and tests ended per minute."""
    done = _ended(progress)
    return f"run: {workers_n} workers, {done} tests ended in {elapsed / 60:.0f} min ({done / max(elapsed / 60, 1e-9):.1f} tests/min)"


def gave_up_lines(script: str, log: Path, progress: Path, *, workers_n: int | None = None, elapsed: float | None = None,
                  stalled: Stalled | None = None) -> list[str]:
    if stalled is None:
        lines = [f"FAILED (gave up after {give_up_label()}): devbox run {script} (log: {log})"]
    else:
        lines = [f"FAILED (gave up: no test ended for {round(stalled.seconds / 60)} min): devbox run {script} (log: {log})"]
    if workers_n is not None and elapsed is not None:
        lines.append(rate_line(progress, workers_n, elapsed))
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
