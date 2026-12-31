"""Spec 293 tests: `cplat pr wait` in a limited session.

AC-293.4 `cplat pr wait` works with the session's App token and never switches to the person's login. The refused rerun/cancel
tests are the decision of the stop of spec-293.1 (Actions read only, task t10), not a criterion: they pin that the refusal is said
with the command to run outside the session, not its exact wording.

Seams as in test_ship_checks: `ship.gh` (the Gh fake), `ship.say`, the clock. A refusal is the exit code and stderr `ship.gh` records."""
import os

import pytest

import core
import ship
import support_242 as s
from test_ship import repo, to_land  # noqa: F401  (repo is a fixture)
from test_ship_checks import check, gh, running  # noqa: F401  (gh is a fixture)

REFUSAL = "gh: Resource not accessible by integration (HTTP 403)"


@pytest.fixture
def refusing(gh, monkeypatch):  # noqa: F811
    """`gh run rerun|cancel` fail with HTTP 403, as an App token that may only read runs would."""
    inner = ship.gh

    def wrapped(args, *, cwd, check=True):
        out = inner(args, cwd=cwd, check=check)
        if args[:2] in (["run", "rerun"], ["run", "cancel"]):
            ship.GH_ERRORS[" ".join(args[:2])] = REFUSAL
            ship.GH_CODES[" ".join(args[:2])] = 1
        return out
    monkeypatch.setattr(ship, "gh", wrapped)
    return gh


def stale(repo, gh):  # noqa: F811
    to_land(repo, gh)
    gh.checks = [[running("quality")]]
    gh.run_status["42"] = ["completed"]
    with pytest.raises(core.PlatformError, match="also after a rerun"):
        ship.land(repo, timeout=3600, interval=20)


def refused_lines(said: list[str], verb: str) -> list[str]:
    return [ln for ln in said if verb in ln and "refused" in ln.lower()]


def test_pr_wait_in_a_limited_session_judges_and_merges_without_the_persons_login(repo, gh, monkeypatch):  # AC-293.4
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    monkeypatch.delenv("CPLAT_GH_LOGIN", raising=False)
    assert s.mod("ghaccess").limited() == "shop"
    inner, logins = ship.gh, []

    def spy(args, *, cwd, check=True):
        logins.append(os.environ.get("CPLAT_GH_LOGIN"))
        return inner(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", spy)
    to_land(repo, gh)
    gh.checks = [[check("test", "pass")]]
    ok, lines = ship.land(repo, timeout=600, interval=10)
    assert ok and gh.merges, lines
    assert logins and set(logins) == {None}


def test_a_refused_rerun_in_a_limited_session_is_said_with_the_command_to_run_outside(repo, refusing, monkeypatch):  # t10
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    stale(repo, refusing)
    lines = refused_lines(refusing.said, "rerun")
    assert len(lines) == 1, refusing.said
    line = lines[0]
    assert "gh run rerun 42 -R acme/shop-api" in line and "outside the session" in line


def test_a_refused_cancel_is_said_likewise(repo, refusing, monkeypatch):  # t10
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    ship.cancel_and_rerun(repo, "acme/shop-api", "42", wait=0)
    lines = refused_lines(refusing.said, "cancel")
    assert len(lines) == 1, refusing.said
    line = lines[0]
    assert "gh run cancel 42 -R acme/shop-api" in line and "outside the session" in line


def test_the_refusal_is_not_announced_outside_a_limited_session(repo, refusing, monkeypatch):  # t10
    monkeypatch.delenv("CPLAT_GH_ACCESS", raising=False)
    assert s.mod("ghaccess").limited() is None
    stale(repo, refusing)
    assert not refused_lines(refusing.said, "rerun")


def test_a_cancelled_run_the_session_may_not_rerun_is_no_red_check_but_a_command_for_a_person(repo, refusing, monkeypatch):  # #1894
    monkeypatch.setenv("CPLAT_GH_ACCESS", "limited:shop")
    to_land(repo, refusing)
    refusing.checks = [[check("Analyze (actions)", "cancel")]]
    with pytest.raises(core.PlatformError, match="may not rerun it") as e:
        ship.land(repo, timeout=3600, interval=20)
    assert "gh run rerun 42 -R acme/shop-api" in str(e.value.hint)
    assert not any("red" in ln or "fail" in ln for ln in refusing.said), refusing.said
