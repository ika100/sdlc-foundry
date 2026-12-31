"""AC-270.12: the hung and stalled watches count growth of the log and the progress file (fake process and clock)."""
import subprocess
import types

import pytest

import quiet_limit


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class FakeProc:
    """`wait` advances the fake clock by the timeout and calls `tick(seconds since start)` first."""

    def __init__(self, clock, tick):
        self.clock, self.tick, self.t0 = clock, tick, clock.now

    def wait(self, timeout=None):
        self.tick(self.clock.now - self.t0)
        self.clock.now += timeout
        raise subprocess.TimeoutExpired("fake", timeout)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(quiet_limit, "time", types.SimpleNamespace(monotonic=c.monotonic, sleep=lambda s: None))
    return c


def append(path, text="x\n"):
    with path.open("a") as fh:
        fh.write(text)


def run(clock, tmp_path, tick, **kw):
    proc = FakeProc(clock, tick)
    got = quiet_limit.wait_until(proc, clock.now + 100000, **kw)
    return got, clock.now - proc.t0


def files(tmp_path):
    log, progress = tmp_path / "t.log", tmp_path / "t.log.progress"
    log.write_text("")
    progress.write_text("start t::slow\n")
    return log, progress


def test_a_slow_test_is_hung_only_after_the_log_stops_growing(clock, tmp_path):
    log, progress = files(tmp_path)

    def tick(t):
        if t < 400:
            append(log)

    got, at = run(clock, tmp_path, tick, watch=progress, progress=progress, log=log)
    assert got == quiet_limit.Hung("t::slow", quiet_limit.HUNG_SECONDS)
    assert 400 + quiet_limit.HUNG_SECONDS <= at <= 400 + quiet_limit.HUNG_SECONDS + 2 * quiet_limit.POLL_SECONDS


def test_growth_of_the_progress_file_alone_counts(clock, tmp_path):
    log, progress = files(tmp_path)

    def tick(t):
        if t < 400:
            append(progress, "note\n")

    got, at = run(clock, tmp_path, tick, watch=progress, progress=progress, log=log)
    assert isinstance(got, quiet_limit.Hung)
    assert at >= 400 + quiet_limit.HUNG_SECONDS


def test_no_stall_while_the_log_grows_without_a_test_end(clock, tmp_path):
    log, progress = files(tmp_path)

    def tick(t):
        if t < 400:
            append(log)

    got, at = run(clock, tmp_path, tick, stall=300.0, progress=progress, log=log)
    assert got == quiet_limit.Stalled(300.0)
    assert 700 <= at <= 700 + 2 * quiet_limit.POLL_SECONDS


def test_no_growth_hangs_and_stalls_at_the_old_times(clock, tmp_path):
    log, progress = files(tmp_path)
    got, at = run(clock, tmp_path, lambda t: None, watch=progress, progress=progress, log=log)
    assert isinstance(got, quiet_limit.Hung)
    assert quiet_limit.HUNG_SECONDS <= at <= quiet_limit.HUNG_SECONDS + 2 * quiet_limit.POLL_SECONDS

    log, progress = files(tmp_path)
    got, at = run(clock, tmp_path, lambda t: None, stall=300.0, progress=progress, log=log)
    assert got == quiet_limit.Stalled(300.0)
    assert 300 <= at <= 300 + 2 * quiet_limit.POLL_SECONDS
