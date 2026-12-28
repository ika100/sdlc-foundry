"""#1152: time slept out a GitHub rate limit counts towards neither the no-checks grace nor the timeout of `cplat pr wait`,
and the checks are read again after such a wait before anything is reported."""
import subprocess

import pytest

import core
import pr as prmod
import ship
from test_ship import check
from test_tags_and_wait import fake  # noqa: F401  (fixture)

PR = "https://github.com/acme/other/pull/5"
GRAPHQL = "GraphQL: API rate limit already exceeded for user ID 1."


@pytest.fixture()
def rate(monkeypatch, fake):  # noqa: F811
    """A rate-limit wait of `seconds` inside the next `gh pr checks` call: the fake clock moves on and core counts it."""
    monkeypatch.setattr(core, "_RATE_WAITED", [0.0])
    waits: list[float] = []
    inner = ship.gh

    def gh(args, *, cwd, check=True):
        if args[:2] == ["pr", "checks"] and waits:
            seconds = waits.pop(0)
            ship.sleep(seconds)                  # the fake clock (ship.now) moves on
            core._RATE_WAITED[0] += seconds      # as core.run counts a rate-limit sleep
        return inner(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", gh)
    return waits


def test_a_rate_limit_wait_does_not_use_up_the_no_checks_grace(fake, rate, tmp_path):  # noqa: F811
    """The journey-29 case: a 10-minute wait for the reset, then an empty answer, is no `no CI checks` (#1152)."""
    rate.append(600)
    fake.checks = [[], [], [check("e2e", "pass")]]
    ok, _ = prmod.wait(tmp_path, PR, True, 3600, 10, 300)
    assert ok and fake.merges == [PR]
    assert any("rate limit" in s and "reading the checks again" in s for s in fake.said)


def test_a_rate_limit_wait_does_not_count_towards_the_timeout(fake, rate, tmp_path):  # noqa: F811
    """A 20-minute wait inside a 15-minute timeout still reads the checks and merges on green (#1152)."""
    rate.append(1200)
    fake.checks = [[check("e2e", "pending")], [check("e2e", "pending")], [check("e2e", "pass")]]
    ok, _ = prmod.wait(tmp_path, PR, True, 900, 10, 300)
    assert ok and fake.merges == [PR]


def test_the_answer_from_across_a_wait_is_read_again_before_it_is_reported(fake, rate, tmp_path):  # noqa: F811
    """A red answer straddling a rate-limit wait is not reported; the next read is (#1152)."""
    rate.append(600)
    fake.checks = [[check("e2e", "fail")], [check("e2e", "pass")]]
    ok, _ = prmod.wait(tmp_path, PR, True, 3600, 10, 300)
    assert ok and fake.merges == [PR]


def test_without_a_rate_limit_wait_the_grace_still_ends_the_wait(fake, rate, tmp_path):  # noqa: F811
    """The grace period itself is unchanged: a PR that never reports a check still stops (#370, #1152)."""
    fake.checks = [[]]
    with pytest.raises(ship.NoChecks):
        prmod.wait(tmp_path, PR, True, 3600, 10, 300)


def test_core_run_counts_the_seconds_it_slept_for_the_rate_limit(monkeypatch):
    """The counter the wait clock reads is what core.run slept for GitHub's limit (#1152)."""
    monkeypatch.setattr(core, "_RATE_WAITED", [0.0])
    monkeypatch.setattr(core, "RATE_WAIT_HOOKS", [])
    clock = {"t": 1000.0}
    monkeypatch.setattr(core, "now", lambda: clock["t"])
    monkeypatch.setattr(core, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    monkeypatch.setattr(core, "_journey_wait", lambda *a: None)
    answers = [(1, GRAPHQL), (0, "")]

    def fake_run(cmd, **kw):
        if cmd[:3] == ["gh", "api", "rate_limit"]:
            out = str(int(clock["t"]) + 570) if ".reset" in cmd[-1] else "0"
            return subprocess.CompletedProcess(cmd, 0, out, "")
        rc, err = answers.pop(0)
        return subprocess.CompletedProcess(cmd, rc, "[]", err)
    monkeypatch.setattr(core.subprocess, "run", fake_run)
    core.run(["gh", "pr", "checks", "5"])
    assert core.rate_waited() == 600


def test_the_wait_clock_leaves_out_the_rate_limit_waits(monkeypatch):
    monkeypatch.setattr(core, "_RATE_WAITED", [250.0])
    monkeypatch.setattr(ship, "now", lambda: 1000.0)
    assert ship.wait_clock() == 750.0
