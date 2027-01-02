"""Unit tests of `dispatch_drain_wait.wait` (spec 302) on a fake state and a fake clock: the order of its decisions."""
import dispatch_drain
import dispatch_drain_wait as dw
import dispatch_state as ds
import dispatch_view
import pytest

SINCE = "2026-11-10T12:00:00Z"
OVER = "2026-11-10T12:10:00Z"
GONE = "GONE: no dispatcher process runs (cplat dispatch start)"


class Fake:
    """State, loop and clock in one object; `sleep` advances the clock and runs the test's hook."""

    def __init__(self, monkeypatch, *, since=SINCE, written=None, alive=True, hook=None):
        self.t = 0.0
        self.alive = alive
        self.hook = hook
        self.looks = 0
        self.state = {"steering": {"paused": "drain"}, "drain": {"since": since, "written": written}, "history": []}
        monkeypatch.setattr(ds, "load", lambda slug: self.state)
        monkeypatch.setattr(ds, "loop_alive", lambda slug: self.alive)
        monkeypatch.setattr(dispatch_drain, "settle", lambda repo, slug: False)
        monkeypatch.setattr(dispatch_view, "open_lines", lambda slug: (1, ["  issue-1.1 #1 build since 12:00"]))
        monkeypatch.setattr(dispatch_drain, "when", lambda utc_iso, now=None: utc_iso[11:16])

    def clock(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.looks += 1
        assert self.looks < 500, "the wait never ended"
        if self.hook:
            self.hook(self, self.looks)
        self.t += seconds

    def end(self, unit: str, at: str = "2026-11-11T12:05:00", outcome: str = "done") -> None:
        self.state["history"].append({"unit": unit, "item": "#1", "outcome": outcome, "reason": None, "ended_at": at})

    def run(self, timeout: float = 540, since: str = SINCE) -> tuple[int, list[str]]:
        return dw.wait("repo", "a/b", since, timeout, sleep=self.sleep, clock=self.clock)


@pytest.mark.parametrize("alive", [True, False])
def test_a_drain_that_is_over_returns_at_once_with_or_without_a_loop(monkeypatch, alive):
    fake = Fake(monkeypatch, written=OVER, alive=alive)
    code, lines = fake.run()
    assert code == 0 and lines == ["DRAINED: since 12:10"]
    assert fake.looks == 0


def test_it_lists_the_units_ended_since_the_drain_began(monkeypatch):
    fake = Fake(monkeypatch, written=OVER)
    fake.end("issue-1.1")
    code, lines = fake.run()
    assert code == 0 and lines[0] == "DRAINED: since 12:10" and len(lines) == 2 and lines[1].startswith("  issue-1.1 #1 ")


def test_a_lifted_drain_ends_with_exit_1(monkeypatch):
    def hook(fake, n):
        if n == 2:
            fake.state["steering"]["paused"] = None
    fake = Fake(monkeypatch, hook=hook)
    code, lines = fake.run()
    assert code == 1 and lines == [dw.LIFTED_LINE]


def test_a_drain_lifted_and_begun_again_is_another_drain(monkeypatch):
    def hook(fake, n):
        if n == 2:
            fake.state["drain"] = {"since": "2026-11-10T12:30:00Z", "written": None}
    fake = Fake(monkeypatch, hook=hook)
    fake.end("issue-1.1")
    code, lines = fake.run()
    assert code == 1 and lines[0] == dw.LIFTED_LINE and len(lines) == 2


def test_gone_after_60_seconds_without_a_loop(monkeypatch):
    fake = Fake(monkeypatch, alive=False)
    code, lines = fake.run(600)
    assert code == 3 and lines[:2] == [GONE, "  issue-1.1 #1 build since 12:00"]
    assert 60 <= fake.t < 70


def test_a_loop_gap_of_30_seconds_does_not_end_the_wait(monkeypatch):
    def hook(fake, n):
        fake.alive = not 0 <= fake.t < 30 and not 60 <= fake.t < 70
        if fake.t >= 100:
            fake.state["drain"]["written"] = OVER
    fake = Fake(monkeypatch, alive=False, hook=hook)
    code, _ = fake.run(600)
    assert code == 0 and fake.t >= 100


def test_timeout_and_a_second_call_counts_the_same_ended_units(monkeypatch):
    fake = Fake(monkeypatch)
    code, lines = fake.run(5)
    assert code == 2 and lines == ["TIMEOUT: 1 unit(s) running after 5s", "  issue-1.1 #1 build since 12:00"]
    fake.end("issue-1.1")
    code, lines = fake.run(5)
    assert code == 2 and len(lines) == 3 and lines[2].startswith("  issue-1.1 #1 ")
    fake.state["drain"]["written"] = OVER
    code, lines = fake.run(5)
    assert code == 0 and lines[1].startswith("  issue-1.1 #1 ")
